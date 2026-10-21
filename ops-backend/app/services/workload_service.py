"""Production Deployment operations with explicit persistence and bounded waiting."""

import logging
import threading

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.timezone import beijing_now, format_datetime
from app.db.session import SessionLocal
from app.models.workload import WorkloadOperation
from app.services.k8s_service import K8sService
from app.services.swr_image_service import image_tag, list_image_versions, resolve_image_version

logger = logging.getLogger(__name__)

PROD_WORKLOAD_NAMESPACE = "default"
_ACTIVE_STATUSES = ("queued", "running")


def _image_client() -> K8sService:
    if not settings.k8s_kubeconfig_prod:
        raise ValueError("未配置 K8S_KUBECONFIG_PROD，无法确认生产集群，已停止镜像切换")
    return K8sService("prod")


def list_workloads() -> list[dict]:
    service = K8sService("prod")
    try:
        return service.list_deployment_workloads(PROD_WORKLOAD_NAMESPACE)
    finally:
        service.close()


def list_operations(db: Session, limit: int = 20) -> list[dict]:
    operations = (
        db.query(WorkloadOperation)
        .order_by(WorkloadOperation.id.desc())
        .limit(limit)
        .all()
    )
    return [operation_dict(operation) for operation in operations]


def create_restart_operation(db: Session, deployment_name: str, confirmation_name: str, user) -> WorkloadOperation:
    return _create_operation(db, deployment_name, confirmation_name, "restart", None, user)


def create_scale_operation(
    db: Session,
    deployment_name: str,
    confirmation_name: str,
    target_replicas: int,
    user,
) -> WorkloadOperation:
    if target_replicas > settings.k8s_workload_max_replicas:
        raise ValueError(f"目标副本数不能超过 {settings.k8s_workload_max_replicas}")
    return _create_operation(db, deployment_name, confirmation_name, "scale", target_replicas, user)


def workload_image_versions(deployment_name: str, container_name: str = "", offset: int = 0,
                            keyword: str = "") -> dict:
    service = _image_client()
    try:
        context = service.get_deployment_image_context(deployment_name, PROD_WORKLOAD_NAMESPACE)
        containers = context["containers"]
        if not container_name and len(containers) == 1:
            container_name = containers[0]["name"]
        container = next((item for item in containers if item["name"] == container_name), None)
        if container_name and container is None:
            raise ValueError("所选容器不存在，请重新选择")
        versions = list_image_versions(container["image"], offset=offset, keyword=keyword) if container else {
            "items": [], "has_more": False, "next_offset": 0, "repository": "",
        }
        return {**context, **versions, "container_name": container_name,
                "current_image": container["image"] if container else ""}
    finally:
        service.close()


def create_image_operation(db: Session, deployment_name: str, data, user) -> WorkloadOperation:
    if deployment_name != data.confirmation_name:
        raise ValueError("确认工作负载名称与目标不一致")
    service = _image_client()
    try:
        context = service.get_deployment_image_context(deployment_name, PROD_WORKLOAD_NAMESPACE)
    finally:
        service.close()
    if context["paused"]:
        raise ValueError("工作负载已暂停更新，请先在 Kubernetes 确认状态")
    if context["strategy_type"] != "RollingUpdate":
        raise ValueError("工作负载不是滚动更新策略，已停止镜像切换，请先核对 Kubernetes 更新策略")
    if context["resource_version"] != data.resource_version or context["deployment_uid"] != data.deployment_uid:
        raise ValueError("工作负载已发生变化，请刷新版本列表并重新确认")
    container = next((item for item in context["containers"] if item["name"] == data.container_name), None)
    if not container or container["image"] != data.expected_image:
        raise ValueError("所选容器或当前镜像已发生变化，请重新确认")
    target = resolve_image_version(container["image"], data.target_tag, data.target_digest)
    return _create_operation(db, deployment_name, data.confirmation_name, "image", None, user, {
        "container_name": data.container_name, "previous_image": data.expected_image,
        "target_image": target, "resource_version": data.resource_version,
        "deployment_uid": data.deployment_uid, "reason": data.reason,
    })


def _create_operation(
    db: Session,
    deployment_name: str,
    confirmation_name: str,
    operation_type: str,
    target_replicas: int | None,
    user,
    image_details: dict | None = None,
) -> WorkloadOperation:
    if deployment_name != confirmation_name:
        raise ValueError("确认服务名与目标 Deployment 不一致")
    if not image_details:
        _verify_deployment_exists(deployment_name)

    operation = WorkloadOperation(
        operation_type=operation_type,
        deployment_name=deployment_name,
        namespace=PROD_WORKLOAD_NAMESPACE,
        target_replicas=target_replicas,
        created_by=user.id,
        created_name=user.username,
        create_user=user.id,
        update_user=user.id,
        **(image_details or {}),
    )
    db.add(operation)
    db.commit()
    db.refresh(operation)
    logger.info("Workload operation queued: operation_id=%s deployment=%s type=%s user=%s", operation.id, deployment_name, operation_type, user.username)

    thread = threading.Thread(
        target=_run_operation,
        args=(operation.id,),
        daemon=True,
        name=f"workload-operation-{operation.id}",
    )
    try:
        thread.start()
    except Exception as exc:
        operation.status = "failed"
        operation.message = f"后台操作任务启动失败：{exc}"[:2000]
        operation.finished_at = beijing_now()
        db.commit()
        raise RuntimeError("后台操作任务启动失败") from exc
    return operation


def _verify_deployment_exists(deployment_name: str) -> None:
    service = K8sService("prod")
    try:
        health = service.get_deployment_health(deployment_name, PROD_WORKLOAD_NAMESPACE)
        if not health["deployment_found"]:
            raise ValueError(f"未找到生产 default 命名空间下的 Deployment：{deployment_name}")
    finally:
        service.close()


def _run_operation(operation_id: int) -> None:
    db = SessionLocal()
    service = None
    deployment_name = ""
    try:
        operation = db.query(WorkloadOperation).filter(WorkloadOperation.id == operation_id).first()
        if not operation or operation.status != "queued":
            return

        deployment_name = operation.deployment_name
        operation.status = "running"
        operation.started_at = beijing_now()
        operation.message = "正在读取生产 default 命名空间下的 Deployment 状态"
        db.commit()

        service = _image_client() if operation.operation_type == "image" else K8sService("prod")
        health = service.get_deployment_health(deployment_name, PROD_WORKLOAD_NAMESPACE)
        if not health["deployment_found"]:
            raise RuntimeError(f"未找到生产 default 命名空间下的 Deployment：{deployment_name}")

        operation.previous_replicas = health["desired_replicas"]
        if operation.operation_type == "image":
            resolve_image_version(operation.previous_image, image_tag(operation.target_image), operation.target_image.split("@", 1)[1])
            patched = service.change_deployment_image(
                deployment_name, PROD_WORKLOAD_NAMESPACE, operation.container_name,
                operation.previous_image, operation.target_image, operation.resource_version, operation.deployment_uid,
            )
            operation.message = "已下发选定容器的目标镜像，等待目标版本 Pod 全部就绪"
        elif operation.operation_type == "restart":
            patched = service.restart_deployment(deployment_name, PROD_WORKLOAD_NAMESPACE)
            operation.message = "已发起单个 Deployment 的滚动更新，等待 Pod 全部就绪"
        elif operation.operation_type == "scale":
            if operation.target_replicas == operation.previous_replicas:
                operation.status = "success"
                operation.message = f"目标副本数已是 {operation.target_replicas}，无需调整"
                operation.finished_at = beijing_now()
                db.commit()
                return
            patched = service.scale_deployment(deployment_name, PROD_WORKLOAD_NAMESPACE, operation.target_replicas)
            operation.message = f"已将期望副本调整为 {operation.target_replicas}，等待副本全部就绪"
        else:
            raise RuntimeError(f"不支持的工作负载操作：{operation.operation_type}")

        operation.expected_generation = patched.metadata.generation or 0
        if not operation.expected_generation:
            raise RuntimeError("未获取到 Deployment 更新后的 generation，已停止追踪本次操作")
        db.commit()
        image_check = {"container_name": operation.container_name, "expected_image": operation.target_image} if operation.operation_type == "image" else {}
        health = service.wait_for_deployment_rollout(
            deployment_name=deployment_name,
            namespace=PROD_WORKLOAD_NAMESPACE,
            expected_generation=operation.expected_generation,
            expected_replicas=operation.target_replicas or operation.previous_replicas,
            timeout_seconds=settings.k8s_workload_operation_timeout_seconds,
            **image_check,
        )
        operation.status = "success"
        operation.message = (
            f"操作完成：期望副本 {health['desired_replicas']}，"
            f"就绪 {health['ready_replicas']}，可用 {health['available_replicas']}"
        )
        operation.finished_at = beijing_now()
        db.commit()
        logger.info(
            "Workload operation completed: operation_id=%s deployment=%s type=%s",
            operation.id,
            deployment_name,
            operation.operation_type,
        )
    except Exception as exc:
        db.rollback()
        operation = db.query(WorkloadOperation).filter(WorkloadOperation.id == operation_id).first()
        if operation:
            operation.status = "failed"
            operation.message = str(exc)[:2000]
            operation.finished_at = beijing_now()
            db.commit()
            deployment_name = operation.deployment_name
        logger.exception("Workload operation failed: operation_id=%s deployment=%s", operation_id, deployment_name)
    finally:
        try:
            if service:
                service.close()
        finally:
            db.close()


def recover_interrupted_operations() -> int:
    """A process restart cannot prove an in-flight Kubernetes write completed."""
    db = SessionLocal()
    try:
        operations = db.query(WorkloadOperation).filter(WorkloadOperation.status.in_(_ACTIVE_STATUSES)).all()
        now = beijing_now()
        for operation in operations:
            operation.status = "interrupted"
            operation.message = "后端服务重启，无法确认操作最终结果，请到 Kubernetes 核对后再发起新操作"
            operation.finished_at = now
        db.commit()
        if operations:
            logger.warning("Marked %s interrupted workload operations after startup", len(operations))
        return len(operations)
    finally:
        db.close()


def operation_dict(operation: WorkloadOperation) -> dict:
    return {
        "id": operation.id,
        "operation_type": operation.operation_type,
        "deployment_name": operation.deployment_name,
        "namespace": operation.namespace,
        "status": operation.status,
        "previous_replicas": operation.previous_replicas,
        "target_replicas": operation.target_replicas,
        "expected_generation": operation.expected_generation,
        "container_name": operation.container_name,
        "previous_image": operation.previous_image,
        "target_image": operation.target_image,
        "reason": operation.reason,
        "message": operation.message,
        "created_name": operation.created_name,
        "started_at": format_datetime(operation.started_at),
        "finished_at": format_datetime(operation.finished_at),
        "create_time": format_datetime(operation.create_time),
    }
