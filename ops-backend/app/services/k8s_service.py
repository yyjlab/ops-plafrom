import logging
import time
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings

logger = logging.getLogger("uvicorn.error")

try:
    from kubernetes import client, config as k8s_config
    from kubernetes.client.rest import ApiException

    HAS_K8S = True
except ImportError:
    HAS_K8S = False


def deployment_label_selector(selector: Any) -> str:
    """Convert a Kubernetes LabelSelector object to a pod-list selector string."""
    parts = [f"{key}={value}" for key, value in (selector.match_labels or {}).items()]
    for expression in selector.match_expressions or []:
        key, operator, values = expression.key, expression.operator, expression.values or []
        if operator == "In":
            if not values:
                raise RuntimeError(f"标签表达式 {key} In 缺少取值")
            parts.append(f"{key} in ({','.join(values)})")
        elif operator == "NotIn":
            if not values:
                raise RuntimeError(f"标签表达式 {key} NotIn 缺少取值")
            parts.append(f"{key} notin ({','.join(values)})")
        elif operator == "Exists":
            parts.append(key)
        elif operator == "DoesNotExist":
            parts.append(f"!{key}")
        else:
            raise RuntimeError(f"不支持的标签表达式操作符：{operator}")
    if not parts:
        raise RuntimeError("Deployment 未配置 Pod 标签选择器，无法精确查询 Pod")
    return ",".join(parts)


class K8sService:
    """Kubernetes access bound to one environment-specific ApiClient."""

    def __init__(self, env: str = "test"):
        self.env = env
        self.api_client = None
        if not HAS_K8S:
            return
        self.api_client = self._create_api_client()

    def _create_api_client(self):
        kubeconfig = getattr(settings, f"k8s_kubeconfig_{self.env}", "")
        if kubeconfig:
            try:
                logger.info("Loading kubeconfig for environment=%s path=%s", self.env, kubeconfig)
                return k8s_config.new_client_from_config(config_file=kubeconfig)
            except Exception as exc:
                logger.exception("Failed to load kubeconfig for environment=%s path=%s", self.env, kubeconfig)
                raise RuntimeError(f"容器环境 {self.env} 的 kubeconfig 无法加载，请检查配置路径") from exc
        configuration = client.Configuration()
        try:
            k8s_config.load_incluster_config(client_configuration=configuration)
            return client.ApiClient(configuration=configuration)
        except Exception:
            try:
                return k8s_config.new_client_from_config()
            except Exception as exc:
                raise RuntimeError(
                    f"容器环境 {self.env} 尚未配置 kubeconfig。请设置 K8S_KUBECONFIG_{self.env.upper()}"
                ) from exc

    def apps_api(self):
        self._ensure_client()
        return client.AppsV1Api(api_client=self.api_client)

    def core_api(self):
        self._ensure_client()
        return client.CoreV1Api(api_client=self.api_client)

    def close(self) -> None:
        if self.api_client:
            self.api_client.close()
            self.api_client = None

    def _ensure_client(self) -> None:
        if not HAS_K8S:
            raise RuntimeError("kubernetes 库未安装，请执行: pip install kubernetes")
        if not self.api_client:
            raise RuntimeError(f"容器环境 {self.env} 的 Kubernetes Client 未初始化")

    def get_pod_status(self, namespace: str = "", application: str = "", status: str = "") -> list[dict[str, Any]]:
        v1 = self.core_api()
        try:
            logger.info(
                "Querying pods environment=%s namespace=%s application=%s status=%s",
                self.env,
                namespace or "*",
                application or "*",
                status or "*",
            )
            if namespace:
                pods = v1.list_namespaced_pod(namespace=namespace, _request_timeout=30)
            else:
                pods = v1.list_pod_for_all_namespaces(_request_timeout=30)
        except Exception as exc:
            logger.exception("Kubernetes pod query failed environment=%s", self.env)
            message = str(exc)
            if "doesn't match" in message or "hostname" in message.lower():
                raise RuntimeError(
                    "Kubernetes API 证书与 kubeconfig 的 server 地址不匹配。"
                    "请使用集群下载的原始 kubeconfig，或将 server 改为证书包含的 API 地址。"
                ) from exc
            raise
        result = []
        for pod in pods.items:
            restart_count = sum(container.restart_count for container in (pod.status.container_statuses or []))
            images = [self._simplify_image(container.image) for container in pod.spec.containers]
            labels = pod.metadata.labels or {}
            app_name = labels.get("app.kubernetes.io/name") or labels.get("app") or ""
            pod_status = pod.status.phase or "Unknown"
            if application and application.lower() not in app_name.lower() and application.lower() not in pod.metadata.name.lower():
                continue
            if status and pod_status.lower() != status.lower():
                continue
            result.append({
                "name": pod.metadata.name,
                "namespace": pod.metadata.namespace,
                "application": app_name,
                "status": pod_status,
                "restart_count": restart_count,
                "node": pod.spec.node_name or "",
                "node_ip": pod.status.host_ip or pod.spec.node_name or "",
                "running_time": self._format_duration(pod.status.start_time),
                "cpu_resources": self._format_container_resources(pod.spec.containers, "cpu"),
                "memory_resources": self._format_container_resources(pod.spec.containers, "memory"),
                "images": images,
                "containers": [container.name for container in pod.spec.containers],
            })
        logger.info("Kubernetes pod query completed environment=%s total=%s", self.env, len(result))
        return result

    def get_pod_logs(self, pod_name: str, container: str = "", tail_lines: int = 200) -> dict[str, Any]:
        self._ensure_client()
        logger.info(
            "Querying pod logs environment=%s namespace=default pod=%s container=%s tail_lines=%s",
            self.env,
            pod_name,
            container or "<default>",
            tail_lines,
        )
        try:
            content = self.core_api().read_namespaced_pod_log(
                name=pod_name,
                namespace="default",
                container=container or None,
                tail_lines=tail_lines,
                timestamps=True,
                _request_timeout=30,
            )
        except ApiException as exc:
            logger.exception("Kubernetes pod log query failed environment=%s pod=%s", self.env, pod_name)
            if exc.status == 404:
                raise RuntimeError("未找到该 Pod 或容器日志") from exc
            raise RuntimeError(f"读取容器日志失败：{exc.reason}") from exc
        except Exception as exc:
            logger.exception("Kubernetes pod log query failed environment=%s pod=%s", self.env, pod_name)
            raise RuntimeError("读取容器日志失败，请检查 kubeconfig 和集群连接") from exc
        logger.info("Kubernetes pod log query completed environment=%s pod=%s", self.env, pod_name)
        return {"pod_name": pod_name, "namespace": "default", "container": container, "tail_lines": tail_lines, "content": content or ""}

    def get_deployment_health(self, deployment_name: str, namespace: str = "default", expected_image: str = "", container_name: str = "") -> dict[str, Any]:
        """Return a deployment-level health snapshot and its selected pods."""
        apps, v1 = self.apps_api(), self.core_api()
        try:
            deployment = apps.read_namespaced_deployment(name=deployment_name, namespace=namespace, _request_timeout=30)
        except ApiException as exc:
            if exc.status == 404:
                return self._missing_deployment_health(deployment_name, namespace)
            raise RuntimeError(f"读取 Deployment 失败：{exc.reason}") from exc
        except Exception as exc:
            logger.exception(
                "Kubernetes Deployment query failed environment=%s namespace=%s deployment=%s",
                self.env,
                namespace,
                deployment_name,
            )
            raise RuntimeError("读取 Deployment 失败，请检查 Kubernetes 集群连接和权限") from exc

        containers = deployment.spec.template.spec.containers or []
        if not containers:
            raise RuntimeError(f"Deployment {deployment_name} 没有容器配置")
        main_container = next((item for item in containers if item.name == container_name), None) if container_name else containers[0]
        if main_container is None:
            raise RuntimeError(f"Deployment 缺少容器：{container_name}")
        selector = deployment_label_selector(deployment.spec.selector)
        try:
            pods = v1.list_namespaced_pod(
                namespace=namespace,
                label_selector=selector,
                _request_timeout=30,
            ).items
        except ApiException as exc:
            raise RuntimeError(f"读取 Deployment Pod 状态失败：{exc.reason}") from exc
        except Exception as exc:
            logger.exception(
                "Kubernetes Deployment Pod query failed environment=%s namespace=%s deployment=%s",
                self.env,
                namespace,
                deployment_name,
            )
            raise RuntimeError("读取 Deployment Pod 状态失败，请检查 Kubernetes 集群连接和权限") from exc
        pod_items, restart_count, ready_count, abnormal_reasons = [], 0, 0, []
        pod_image_mismatch = False
        abnormal_waiting = {"CrashLoopBackOff", "ImagePullBackOff", "ErrImagePull", "CreateContainerConfigError", "CreateContainerError", "RunContainerError"}
        for pod in pods:
            pod_container = next((item for item in pod.spec.containers or [] if item.name == main_container.name), None)
            if expected_image and (not pod_container or pod_container.image != expected_image):
                pod_image_mismatch = True
            statuses = pod.status.container_statuses or []
            fallback_status = statuses[0] if statuses and not container_name else None
            container_status = next((status for status in statuses if status.name == main_container.name), fallback_status)
            is_ready = bool(container_status and container_status.ready)
            restarts = container_status.restart_count if container_status else 0
            reason = ""
            scheduling_issue = self._pod_scheduling_issue(pod)
            if container_status and container_status.state:
                if container_status.state.waiting:
                    reason = container_status.state.waiting.reason or ""
                elif container_status.state.terminated:
                    reason = container_status.state.terminated.reason or ""
            if scheduling_issue:
                reason = "Unschedulable"
                abnormal_reasons.append(f"Pod {pod.metadata.name} 调度失败：{scheduling_issue}")
            if pod.status.phase == "Failed" or reason in abnormal_waiting:
                abnormal_reasons.append(reason or pod.status.phase)
            restart_count += restarts
            ready_count += int(is_ready)
            pod_items.append({
                "name": pod.metadata.name,
                "phase": pod.status.phase or "Unknown",
                "ready": is_ready,
                "running_time": self._format_duration(pod.status.start_time),
                "restart_count": restarts,
                "image": pod_container.image if pod_container else "",
                "reason": reason,
                "containers": [container.name for container in (pod.spec.containers or [])],
            })

        desired = deployment.spec.replicas if deployment.spec.replicas is not None else 1
        deployment_status = deployment.status
        updated = deployment_status.updated_replicas or 0
        ready_replicas = deployment_status.ready_replicas or 0
        available = deployment_status.available_replicas or 0
        replicas = deployment_status.replicas or 0
        unavailable = deployment_status.unavailable_replicas or 0
        observed_generation = deployment_status.observed_generation or 0
        generation = deployment.metadata.generation or 0
        rollout_complete = (
            observed_generation >= generation
            and updated == desired
            and ready_replicas == desired
            and available == desired
            and replicas == desired
            and unavailable == 0
            and ready_count == desired
            and len(pod_items) == desired
        )
        if abnormal_reasons:
            health_status, health_label, health_type, detail = "abnormal", "异常", "danger", "、".join(sorted(set(abnormal_reasons)))
        # Old-version pods are expected while a rollout is still progressing.
        elif expected_image and (main_container.image != expected_image or (rollout_complete and pod_image_mismatch)):
            health_status, health_label, health_type, detail = "image_mismatch", "镜像不一致", "danger", "当前镜像与本次发布目标镜像不一致"
        elif rollout_complete:
            health_status, health_label, health_type, detail = "healthy", "健康", "success", "副本已全部就绪"
        else:
            health_status, health_label, health_type, detail = "deploying", "发布中", "warning", f"更新 {updated}/{desired}，就绪 {ready_replicas}/{desired}，可用 {available}/{desired}，当前副本 {replicas}，不可用 {unavailable}"
        return {
            "deployment_name": deployment.metadata.name,
            "deployment_found": True,
            "namespace": namespace,
            "container_name": main_container.name,
            "containers": [{"name": item.name, "image": item.image} for item in containers],
            "current_image": main_container.image,
            "desired_replicas": desired,
            "updated_replicas": updated,
            "ready_replicas": ready_replicas,
            "available_replicas": available,
            "replicas": replicas,
            "unavailable_replicas": unavailable,
            "generation": generation,
            "observed_generation": observed_generation,
            "ready_pods": ready_count,
            "pod_count": len(pod_items),
            "restart_count": restart_count,
            "health_status": health_status,
            "health_label": health_label,
            "health_type": health_type,
            "health_detail": detail,
            "pods": pod_items,
        }

    @staticmethod
    def _missing_deployment_health(deployment_name: str, namespace: str) -> dict[str, Any]:
        return {
            "deployment_name": deployment_name,
            "deployment_found": False,
            "namespace": namespace,
            "container_name": "",
            "containers": [],
            "current_image": "",
            "desired_replicas": 0,
            "updated_replicas": 0,
            "ready_replicas": 0,
            "available_replicas": 0,
            "replicas": 0,
            "unavailable_replicas": 0,
            "generation": 0,
            "observed_generation": 0,
            "ready_pods": 0,
            "pod_count": 0,
            "restart_count": 0,
            "health_status": "not_found",
            "health_label": "未找到",
            "health_type": "info",
            "health_detail": f"未找到 Deployment {deployment_name}",
            "pods": [],
        }

    def list_deployment_workloads(self, namespace: str) -> list[dict[str, Any]]:
        """Return Deployment state only for an explicitly selected namespace."""
        try:
            deployments = self.apps_api().list_namespaced_deployment(namespace=namespace, _request_timeout=30).items
        except ApiException as exc:
            raise RuntimeError(f"读取 Deployment 列表失败：{exc.reason}") from exc
        except Exception as exc:
            logger.exception(
                "Kubernetes Deployment list query failed environment=%s namespace=%s",
                self.env,
                namespace,
            )
            raise RuntimeError("读取 Deployment 列表失败，请检查 Kubernetes 集群连接和权限") from exc
        workloads = []
        for deployment in deployments:
            name = deployment.metadata.name
            workloads.append(self.get_deployment_health(name, namespace=namespace))
        return sorted(workloads, key=lambda item: item["deployment_name"])

    def get_deployment_image_context(self, deployment_name: str, namespace: str) -> dict[str, Any]:
        try:
            deployment = self.apps_api().read_namespaced_deployment(name=deployment_name, namespace=namespace, _request_timeout=30)
        except ApiException as exc:
            if exc.status == 404:
                raise ValueError("工作负载不存在，请刷新列表") from exc
            raise RuntimeError(f"读取工作负载容器失败：{exc.reason}") from exc
        except Exception as exc:
            logger.warning("Deployment image context failed: environment=%s deployment=%s error_type=%s", self.env, deployment_name, type(exc).__name__)
            raise RuntimeError("读取工作负载容器失败，请检查 Kubernetes 连接") from exc
        return {
            "resource_version": deployment.metadata.resource_version,
            "deployment_uid": deployment.metadata.uid,
            "generation": deployment.metadata.generation,
            "paused": bool(deployment.spec.paused),
            "strategy_type": getattr(getattr(deployment.spec, "strategy", None), "type", None) or "RollingUpdate",
            "containers": [{"name": item.name, "image": item.image} for item in deployment.spec.template.spec.containers or []],
        }

    def change_deployment_image(self, deployment_name: str, namespace: str, container_name: str,
                                previous_image: str, target_image: str, resource_version: str, deployment_uid: str):
        context = self.get_deployment_image_context(deployment_name, namespace)
        if context["paused"]:
            raise ValueError("工作负载已暂停更新，请先在 Kubernetes 确认状态")
        if context["strategy_type"] != "RollingUpdate":
            raise ValueError("工作负载不是滚动更新策略，已停止镜像切换，请先核对 Kubernetes 更新策略")
        if context["resource_version"] != resource_version or context["deployment_uid"] != deployment_uid:
            raise ValueError("工作负载已发生变化，请刷新并重新确认")
        index = next((index for index, item in enumerate(context["containers"]) if item["name"] == container_name), None)
        if index is None or context["containers"][index]["image"] != previous_image:
            raise ValueError("所选容器或当前镜像已发生变化，请重新确认")
        path = f"/spec/template/spec/containers/{index}"
        body = [
            {"op": "test", "path": "/metadata/resourceVersion", "value": resource_version},
            {"op": "test", "path": "/metadata/uid", "value": deployment_uid},
            {"op": "test", "path": f"{path}/name", "value": container_name},
            {"op": "test", "path": f"{path}/image", "value": previous_image},
            {"op": "replace", "path": f"{path}/image", "value": target_image},
        ]
        try:
            return self.apps_api().patch_namespaced_deployment(
                name=deployment_name, namespace=namespace, body=body, _request_timeout=30,
            )
        except ApiException as exc:
            if exc.status in (404, 409, 422):
                raise RuntimeError("工作负载已发生变化，版本切换未确认，请刷新核对后重新操作") from exc
            raise RuntimeError(f"切换容器镜像失败：{exc.reason}") from exc
        except Exception as exc:
            logger.warning("Deployment image write unconfirmed: environment=%s deployment=%s error_type=%s", self.env, deployment_name, type(exc).__name__)
            raise RuntimeError("未能确认 Kubernetes 是否接受镜像更新，请核对实际状态后再操作") from exc

    def restart_deployment(self, deployment_name: str, namespace: str):
        """Restart exactly one Deployment by changing its pod-template annotation."""
        restarted_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        body = {
            "spec": {
                "template": {
                    "metadata": {
                        "annotations": {"ops.shunhs.cn/restarted-at": restarted_at}
                    }
                }
            }
        }
        try:
            return self.apps_api().patch_namespaced_deployment(
                name=deployment_name,
                namespace=namespace,
                body=body,
                _request_timeout=30,
            )
        except ApiException as exc:
            if exc.status == 404:
                raise RuntimeError(f"未找到 Deployment：{deployment_name}") from exc
            raise RuntimeError(f"发起 Deployment 滚动更新失败：{exc.reason}") from exc

    def scale_deployment(self, deployment_name: str, namespace: str, target_replicas: int):
        """Scale exactly one Deployment to an already validated replica count."""
        try:
            return self.apps_api().patch_namespaced_deployment(
                name=deployment_name,
                namespace=namespace,
                body={"spec": {"replicas": target_replicas}},
                _request_timeout=30,
            )
        except ApiException as exc:
            if exc.status == 404:
                raise RuntimeError(f"未找到 Deployment：{deployment_name}") from exc
            raise RuntimeError(f"调整 Deployment 副本失败：{exc.reason}") from exc

    def wait_for_deployment_rollout(
        self,
        deployment_name: str,
        namespace: str,
        expected_generation: int,
        expected_replicas: int,
        timeout_seconds: int,
        container_name: str = "",
        expected_image: str = "",
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_seconds
        last_health: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            if expected_image:
                health = self.get_deployment_health(deployment_name, namespace=namespace, expected_image=expected_image, container_name=container_name)
            else:
                health = self.get_deployment_health(deployment_name, namespace=namespace)
            last_health = health
            if not health["deployment_found"]:
                raise RuntimeError(f"等待期间未找到 Deployment：{deployment_name}")
            if health["generation"] > expected_generation:
                raise RuntimeError("Deployment 已被后续变更覆盖，本次操作停止追踪")
            if (
                health["generation"] == expected_generation
                and health["observed_generation"] >= expected_generation
                and health["desired_replicas"] == expected_replicas
                and health["health_status"] == "healthy"
            ):
                return health
            time.sleep(5)
        if last_health:
            detail = last_health["health_detail"]
        else:
            detail = "未获取到 Deployment 状态"
        raise RuntimeError(f"Deployment {deployment_name} 在 {timeout_seconds} 秒内未确认操作完成（{detail}）；Kubernetes 可能仍在更新，请核对实际状态")

    @staticmethod
    def _simplify_image(image: str) -> str:
        return image.split("/")[-1] if "/" in image else image

    @staticmethod
    def _pod_scheduling_issue(pod: Any) -> str:
        """Return Kubernetes scheduler feedback, including insufficient-node-resource details."""
        for condition in pod.status.conditions or []:
            if condition.type != "PodScheduled" or str(condition.status).lower() == "true":
                continue
            if condition.reason == "Unschedulable":
                return (condition.message or condition.reason)[:500]
        return ""

    @staticmethod
    def _format_container_resources(containers: list[Any], resource_name: str) -> str:
        """Format raw Kubernetes resource requests and limits without changing units."""
        values = []
        include_container_name = len(containers) > 1
        for container in containers:
            resources = container.resources
            requests = (resources.requests if resources else None) or {}
            limits = (resources.limits if resources else None) or {}
            request = requests.get(resource_name) or "-"
            limit = limits.get(resource_name) or "-"
            value = f"{request} / {limit}"
            values.append(f"{container.name}: {value}" if include_container_name else value)
        return "; ".join(values) or "-"

    @staticmethod
    def _format_duration(start_time: Any) -> str:
        if not start_time:
            return "unknown"
        from datetime import datetime, timezone

        seconds = int((datetime.now(timezone.utc) - start_time).total_seconds())
        if seconds < 3600:
            return f"{seconds // 60}m"
        if seconds < 86400:
            return f"{seconds // 3600}h"
        return f"{seconds // 86400}d"
