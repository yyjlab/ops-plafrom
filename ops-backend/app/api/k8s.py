from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, get_db, require_system_admin
from app.schemas.common import ApiResponse
from app.schemas.workload import WorkloadConfirmation, WorkloadImageRequest, WorkloadScaleRequest
from app.services.k8s_service import K8sService
from app.services import workload_service

router = APIRouter(prefix="/api/v1/containers", tags=["容器"])
_ENVIRONMENTS = {"test", "pre", "prod"}


@router.get("/workloads")
def list_workloads(_=Depends(require_system_admin)):
    try:
        workloads = workload_service.list_workloads()
        return ApiResponse.ok(data={
            "environment": "prod",
            "namespace": workload_service.PROD_WORKLOAD_NAMESPACE,
            "max_replicas": settings.k8s_workload_max_replicas,
            "items": workloads,
        })
    except Exception as exc:
        return ApiResponse.error(str(exc))


@router.get("/workloads/operations")
def list_workload_operations(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _=Depends(require_system_admin),
):
    return ApiResponse.ok(data={"items": workload_service.list_operations(db, limit)})


@router.post("/workloads/{deployment_name}/restart")
def restart_workload(
    data: WorkloadConfirmation,
    deployment_name: str = Path(min_length=1, max_length=253, pattern=r"^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$"),
    db: Session = Depends(get_db),
    current_user=Depends(require_system_admin),
):
    try:
        operation = workload_service.create_restart_operation(
            db,
            deployment_name,
            data.confirmation_name,
            current_user,
        )
        return ApiResponse.ok(data=workload_service.operation_dict(operation))
    except (ValueError, RuntimeError) as exc:
        db.rollback()
        return ApiResponse.error(str(exc))


@router.post("/workloads/{deployment_name}/scale")
def scale_workload(
    data: WorkloadScaleRequest,
    deployment_name: str = Path(min_length=1, max_length=253, pattern=r"^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$"),
    db: Session = Depends(get_db),
    current_user=Depends(require_system_admin),
):
    try:
        operation = workload_service.create_scale_operation(
            db,
            deployment_name,
            data.confirmation_name,
            data.target_replicas,
            current_user,
        )
        return ApiResponse.ok(data=workload_service.operation_dict(operation))
    except (ValueError, RuntimeError) as exc:
        db.rollback()
        return ApiResponse.error(str(exc))


@router.get("/workloads/{deployment_name}/image-versions")
def image_versions(
    deployment_name: str = Path(min_length=1, max_length=253, pattern=r"^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$"),
    container_name: str = Query("", max_length=253),
    offset: int = Query(0, ge=0),
    keyword: str = Query("", max_length=128, pattern=r"^[a-zA-Z0-9_.-]*$"),
    _=Depends(require_system_admin),
):
    try:
        return ApiResponse.ok(data=workload_service.workload_image_versions(deployment_name, container_name, offset, keyword))
    except (ValueError, RuntimeError) as exc:
        return ApiResponse.error(str(exc))


@router.post("/workloads/{deployment_name}/image")
def change_image(
    data: WorkloadImageRequest,
    deployment_name: str = Path(min_length=1, max_length=253, pattern=r"^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$"),
    db: Session = Depends(get_db),
    current_user=Depends(require_system_admin),
):
    try:
        operation = workload_service.create_image_operation(db, deployment_name, data, current_user)
        return ApiResponse.ok(data=workload_service.operation_dict(operation))
    except (ValueError, RuntimeError) as exc:
        db.rollback()
        return ApiResponse.error(str(exc))


@router.get("/{environment}/pods")
def list_pods(
    environment: str,
    application: str = Query(""),
    status: str = Query(""),
    _=Depends(get_current_user),
):
    if environment not in _ENVIRONMENTS:
        return ApiResponse.error("环境参数无效")
    service = None
    try:
        service = K8sService(environment)
        pods = service.get_pod_status(namespace="default", application=application, status=status)
        return ApiResponse.ok(data={"environment": environment, "total": len(pods), "items": pods})
    except Exception as exc:
        return ApiResponse.error(str(exc))
    finally:
        if service:
            service.close()


@router.get("/{environment}/pods/{pod_name}/logs")
def get_pod_logs(
    environment: str,
    pod_name: str,
    container: str = Query(""),
    tail_lines: int = Query(200, ge=1, le=2000),
    _=Depends(get_current_user),
):
    if environment not in _ENVIRONMENTS:
        return ApiResponse.error("环境参数无效")
    service = None
    try:
        service = K8sService(environment)
        data = service.get_pod_logs(
            pod_name=pod_name,
            container=container,
            tail_lines=tail_lines,
        )
        return ApiResponse.ok(data=data)
    except Exception as exc:
        return ApiResponse.error(str(exc))
    finally:
        if service:
            service.close()
