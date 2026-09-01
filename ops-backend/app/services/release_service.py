"""Pre-production Jenkins batch release execution."""

import base64
import json
import logging
import re
import ssl
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPSHandler, Request, build_opener

from app.core.config import settings
from app.core.timezone import beijing_now
from app.db.session import SessionLocal
from app.models.application import ReleaseBatch, ReleaseItem, ReleaseLog
from app.services.k8s_service import HAS_K8S, K8sService

logger = logging.getLogger(__name__)
_JOB_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")


def parse_jobs(content: str) -> list[str]:
    """Accept the same newline format as the existing shell scripts."""
    jobs, seen = [], set()
    for raw_line in content.splitlines():
        job_name = raw_line.strip()
        if not job_name or job_name.startswith("#"):
            continue
        if not _JOB_NAME_PATTERN.fullmatch(job_name):
            raise ValueError(f"Job 名称格式无效：{job_name}")
        if job_name not in seen:
            seen.add(job_name)
            jobs.append(job_name)
    if not jobs:
        raise ValueError("请至少输入一个 Jenkins Job 名称")
    if len(jobs) > 200:
        raise ValueError("单次最多发布 200 个服务")
    return jobs


def default_interval(release_type: str) -> int:
    return settings.jenkins_pre_frontend_interval_seconds if release_type == "frontend" else settings.jenkins_pre_backend_interval_seconds


def validate_pre_jenkins_settings() -> None:
    if not settings.jenkins_pre_url or not settings.jenkins_pre_username or not (settings.jenkins_pre_api_token or settings.jenkins_pre_password):
        raise ValueError("未配置预发 Jenkins 地址、账号或 API Token")
    if not settings.jenkins_pre_url.startswith(("http://", "https://")):
        raise ValueError("JENKINS_PRE_URL 必须以 http:// 或 https:// 开头")


def start_pre_release(batch_id: int) -> None:
    threading.Thread(target=_run_pre_release, args=(batch_id,), daemon=True, name=f"pre-release-{batch_id}").start()


def start_prod_release(batch_id: int) -> None:
    threading.Thread(target=_run_prod_release, args=(batch_id,), daemon=True, name=f"prod-release-{batch_id}").start()


def validate_prod_release_settings(release_type: str, jobs: list[str]) -> None:
    if release_type == "frontend" or "mall-back" in jobs:
        if not settings.jenkins_prod_url or not settings.jenkins_prod_username or not (settings.jenkins_prod_api_token or settings.jenkins_prod_password):
            raise ValueError("未配置生产 Jenkins 地址、账号或 API Token")
        if not settings.jenkins_prod_url.startswith(("http://", "https://")):
            raise ValueError("JENKINS_PROD_URL 必须以 http:// 或 https:// 开头")
    if release_type == "backend":
        if not HAS_K8S:
            raise ValueError("未安装 Kubernetes 依赖，请执行 pip install -r requirements.txt")
        if not settings.huawei_swr_ak or not settings.huawei_swr_sk or not settings.huawei_swr_namespace:
            raise ValueError("未配置生产 SWR AK、SK 或组织名称")


def _write_log(db, batch: ReleaseBatch, message: str, level: str = "INFO", item: ReleaseItem | None = None) -> None:
    db.add(ReleaseLog(release_batch_id=batch.id, release_item_id=item.id if item else None, level=level, message=message[:4000], create_user=batch.triggered_by, update_user=batch.triggered_by))
    logger.info("Pre release batch=%s%s %s", batch.id, f" job={item.job_name}" if item else "", message)


def _job_path(job_name: str) -> str:
    return "/job/".join(quote(part, safe="") for part in job_name.split("/"))


def _jenkins_opener(verify_tls: bool):
    return build_opener() if verify_tls else build_opener(HTTPSHandler(context=ssl._create_unverified_context()))


def _jenkins_auth_header(username: str, password: str) -> str:
    authorization = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return f"Basic {authorization}"


def _jenkins_crumb(base_url: str, auth_header: str, opener, timeout: int) -> dict[str, str]:
    request = Request(f"{base_url.rstrip('/')}/crumbIssuer/api/json", method="GET", headers={"Authorization": auth_header})
    try:
        with opener.open(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
            field, crumb = data.get("crumbRequestField"), data.get("crumb")
            return {field: crumb} if field and crumb else {}
    except HTTPError as exc:
        if exc.code == 404:
            return {}
        logger.warning("Failed to fetch Jenkins crumb: http_status=%s message=%s", exc.code, exc.reason)
        return {}
    except (URLError, json.JSONDecodeError) as exc:
        logger.warning("Failed to fetch Jenkins crumb: %s", exc)
        return {}


def _jenkins_job_endpoint(base_url: str, job_name: str) -> str:
    return f"{base_url.rstrip('/')}/job/{_job_path(job_name)}/buildWithParameters"


def _trigger_jenkins_job(
    base_url: str,
    username: str,
    password: str,
    timeout: int,
    verify_tls: bool,
    job_name: str,
    parameters: list[dict[str, str]],
) -> tuple[int, str, str]:
    payload = urlencode({parameter["name"]: parameter["value"] for parameter in parameters}).encode("utf-8")
    opener = _jenkins_opener(verify_tls)
    auth_header = _jenkins_auth_header(username, password)
    headers = {"Authorization": auth_header, "Content-Type": "application/x-www-form-urlencoded"}
    headers.update(_jenkins_crumb(base_url, auth_header, opener, timeout))
    request = Request(_jenkins_job_endpoint(base_url, job_name), data=payload, method="POST", headers=headers)
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, response.headers.get("Location", ""), "Jenkins 已接收构建请求"
    except HTTPError as exc:
        message = exc.read().decode("utf-8", errors="replace").strip() or str(exc.reason)
        return exc.code, exc.headers.get("Location", ""), message
    except URLError as exc:
        return 0, "", f"Jenkins 请求异常：{exc.reason}"


def _trigger_job(job_name: str, branch: str, release_type: str) -> tuple[int, str, str]:
    parameters = [{"name": "branch", "value": branch}]
    if release_type == "backend" and job_name == "mall-back":
        parameters.append({"name": "env", "value": "PRE"})
    return _trigger_jenkins_job(
        settings.jenkins_pre_url,
        settings.jenkins_pre_username,
        settings.jenkins_pre_api_token or settings.jenkins_pre_password,
        settings.jenkins_pre_timeout_seconds,
        settings.jenkins_pre_verify_tls,
        job_name,
        parameters,
    )


def _trigger_prod_job(job_name: str, branch: str, release_type: str) -> tuple[int, str, str]:
    parameters = [{"name": "branch", "value": branch}]
    if release_type == "backend" and job_name == "mall-back":
        parameters.append({"name": "env", "value": "PROD"})
    return _trigger_jenkins_job(
        settings.jenkins_prod_url,
        settings.jenkins_prod_username,
        settings.jenkins_prod_api_token or settings.jenkins_prod_password,
        settings.jenkins_prod_timeout_seconds,
        settings.jenkins_prod_verify_tls,
        job_name,
        parameters,
    )


def _latest_swr_image(repository: str) -> str:
    try:
        from huaweicloudsdkcore.auth.credentials import BasicCredentials
        from huaweicloudsdkswr.v2 import ListRepositoryTagsRequest, SwrClient
        from huaweicloudsdkswr.v2.region.swr_region import SwrRegion
    except ImportError as exc:
        raise RuntimeError("未安装华为云 SWR SDK，请执行 pip install -r requirements.txt") from exc

    credentials = BasicCredentials(settings.huawei_swr_ak, settings.huawei_swr_sk)
    swr_client = SwrClient.new_builder().with_credentials(credentials).with_region(SwrRegion.value_of(settings.huawei_swr_region)).build()
    request = ListRepositoryTagsRequest(namespace=settings.huawei_swr_namespace, repository=repository, order_column="updated_at", order_type="desc")
    response = swr_client.list_repository_tags(request)
    tags = response.body or []
    if not tags:
        raise RuntimeError(f"SWR 仓库 {repository} 没有可用镜像 Tag")
    latest = tags[0]
    tag = getattr(latest, "tag", None) or getattr(latest, "Tag", None)
    if not tag and isinstance(latest, dict):
        tag = latest.get("tag") or latest.get("Tag")
    if not tag:
        raise RuntimeError(f"无法解析 SWR 仓库 {repository} 的最新 Tag")
    return f"{settings.huawei_swr_registry.rstrip('/')}/{settings.huawei_swr_namespace}/{repository}:{tag}"


def _read_prod_deployment(name: str):
    service = K8sService("prod")
    try:
        apps = service.apps_api()
        deployment = apps.read_namespaced_deployment(name=name, namespace=settings.k8s_prod_namespace)
        containers = deployment.spec.template.spec.containers or []
        if not containers:
            raise RuntimeError(f"Deployment {name} 没有可发布的容器")
        container = containers[0]
        return service, apps, deployment, container.name, container.image
    except Exception:
        service.close()
        raise


def _update_prod_image(apps, deployment_name: str, container_name: str, target_image: str) -> None:
    body = {"spec": {"template": {"spec": {"containers": [{"name": container_name, "image": target_image}]}}}}
    apps.patch_namespaced_deployment(name=deployment_name, namespace=settings.k8s_prod_namespace, body=body)


def _wait_prod_rollout(apps, deployment_name: str) -> None:
    deadline = time.monotonic() + settings.k8s_prod_rollout_timeout_seconds
    while time.monotonic() < deadline:
        deployment = apps.read_namespaced_deployment(name=deployment_name, namespace=settings.k8s_prod_namespace)
        desired = deployment.spec.replicas if deployment.spec.replicas is not None else 1
        status = deployment.status
        if (status.observed_generation or 0) >= (deployment.metadata.generation or 0) and (status.updated_replicas or 0) >= desired and (status.available_replicas or 0) >= desired:
            return
        time.sleep(5)
    raise RuntimeError(f"Deployment {deployment_name} 在 {settings.k8s_prod_rollout_timeout_seconds} 秒内未完成滚动发布")


def _run_pre_release(batch_id: int) -> None:
    db, batch = SessionLocal(), None
    try:
        batch = db.query(ReleaseBatch).filter(ReleaseBatch.id == batch_id).first()
        if not batch:
            return
        batch.status, batch.started_at = "running", beijing_now()
        _write_log(db, batch, f"开始预发{batch.release_type}发布，共 {batch.total_count} 个 Job，间隔 {batch.interval_seconds} 秒")
        db.commit()
        items = db.query(ReleaseItem).filter(ReleaseItem.release_batch_id == batch.id).order_by(ReleaseItem.sequence.asc()).all()
        for index, item in enumerate(items):
            item.status = "triggering"
            _write_log(db, batch, "开始触发 Jenkins 构建", item=item)
            db.commit()
            status_code, queue_url, message = _trigger_job(item.job_name, batch.branch, batch.release_type)
            item.http_status, item.jenkins_queue_url, item.response_message = status_code or None, queue_url, message[:4000]
            item.triggered_at = item.finished_at = beijing_now()
            if status_code == 201:
                item.status = "triggered"
                batch.success_count += 1
                _write_log(db, batch, f"触发成功，HTTP {status_code}", item=item)
            else:
                item.status = "failed"
                batch.failure_count += 1
                _write_log(db, batch, f"触发失败，HTTP {status_code or '请求异常'}：{message}", "ERROR", item)
            db.commit()
            if index < len(items) - 1 and batch.interval_seconds:
                time.sleep(batch.interval_seconds)
        batch.status = "success" if batch.failure_count == 0 else "partial" if batch.success_count else "failed"
        batch.finished_at = beijing_now()
        _write_log(db, batch, f"批次完成：成功 {batch.success_count}，失败 {batch.failure_count}")
        db.commit()
    except Exception as exc:
        logger.exception("Pre release batch=%s failed", batch_id)
        if batch:
            batch.status, batch.finished_at = "failed", beijing_now()
            _write_log(db, batch, f"批次执行异常：{exc}", "ERROR")
            db.commit()
    finally:
        db.close()


def _run_prod_release(batch_id: int) -> None:
    db, batch = SessionLocal(), None
    try:
        batch = db.query(ReleaseBatch).filter(ReleaseBatch.id == batch_id).first()
        if not batch:
            return
        batch.status, batch.started_at = "running", beijing_now()
        _write_log(db, batch, f"开始生产{batch.release_type}发布，共 {batch.total_count} 个服务，间隔 {batch.interval_seconds} 秒")
        db.commit()
        items = db.query(ReleaseItem).filter(ReleaseItem.release_batch_id == batch.id).order_by(ReleaseItem.sequence.asc()).all()
        for index, item in enumerate(items):
            item.status = "triggering"
            _write_log(db, batch, "开始处理发布项", item=item)
            db.commit()
            k8s_service = None
            try:
                if batch.release_type == "frontend":
                    item.deploy_mode = "jenkins"
                    status_code, queue_url, message = _trigger_prod_job(item.job_name, batch.branch, "frontend")
                    item.http_status, item.jenkins_queue_url, item.response_message = status_code or None, queue_url, message[:4000]
                    item.status = "triggered" if status_code in {200, 201} else "failed"
                    if item.status == "triggered":
                        batch.success_count += 1
                        _write_log(db, batch, f"生产 Jenkins 已接收构建请求，HTTP {status_code}", item=item)
                    else:
                        batch.failure_count += 1
                        _write_log(db, batch, f"生产 Jenkins 触发失败，HTTP {status_code or '请求异常'}：{message}", "ERROR", item)
                else:
                    k8s_service, apps, _, container_name, previous_image = _read_prod_deployment(item.job_name)
                    item.namespace = settings.k8s_prod_namespace
                    item.container_name = container_name
                    item.previous_image = previous_image or ""
                    if item.job_name == "mall-back":
                        item.deploy_mode = "jenkins"
                        _write_log(db, batch, f"已备份当前镜像：{previous_image}；mall-back 按规则转生产 Jenkins 发布", item=item)
                        status_code, queue_url, message = _trigger_prod_job(item.job_name, batch.branch, "backend")
                        item.http_status, item.jenkins_queue_url, item.response_message = status_code or None, queue_url, message[:4000]
                        item.status = "triggered" if status_code in {200, 201} else "failed"
                        if item.status == "triggered":
                            batch.success_count += 1
                            _write_log(db, batch, f"生产 Jenkins 已接收 mall-back 构建请求，HTTP {status_code}", item=item)
                        else:
                            batch.failure_count += 1
                            _write_log(db, batch, f"mall-back Jenkins 触发失败，HTTP {status_code or '请求异常'}：{message}", "ERROR", item)
                    else:
                        item.deploy_mode = "k8s"
                        target_image = _latest_swr_image(item.job_name)
                        item.target_image = target_image
                        _write_log(db, batch, f"已备份镜像 {previous_image}，目标镜像 {target_image}", item=item)
                        db.commit()
                        _update_prod_image(apps, item.job_name, container_name, target_image)
                        item.rollout_status = "rolling"
                        _write_log(db, batch, "Deployment 镜像已更新，等待滚动发布完成", item=item)
                        db.commit()
                        _wait_prod_rollout(apps, item.job_name)
                        item.rollout_status, item.status, item.response_message = "success", "success", "Kubernetes 滚动发布完成"
                        batch.success_count += 1
                        _write_log(db, batch, "Kubernetes 滚动发布完成", item=item)
                item.triggered_at = item.finished_at = beijing_now()
            except Exception as exc:
                logger.exception("Production release batch=%s job=%s failed", batch.id, item.job_name)
                item.status, item.rollout_status, item.response_message, item.finished_at = "failed", "failed", str(exc)[:4000], beijing_now()
                batch.failure_count += 1
                _write_log(db, batch, f"发布失败：{exc}", "ERROR", item)
            finally:
                if k8s_service:
                    k8s_service.close()
            db.commit()
            if index < len(items) - 1 and batch.interval_seconds:
                time.sleep(batch.interval_seconds)
        batch.status = "success" if batch.failure_count == 0 else "partial" if batch.success_count else "failed"
        batch.finished_at = beijing_now()
        _write_log(db, batch, f"生产发布批次完成：成功 {batch.success_count}，失败 {batch.failure_count}")
        db.commit()
    except Exception as exc:
        logger.exception("Production release batch=%s failed", batch_id)
        if batch:
            batch.status, batch.finished_at = "failed", beijing_now()
            _write_log(db, batch, f"批次执行异常：{exc}", "ERROR")
            db.commit()
    finally:
        db.close()
