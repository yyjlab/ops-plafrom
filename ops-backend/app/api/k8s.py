from fastapi import APIRouter, Depends, Query

from app.core.deps import get_current_user
from app.schemas.common import ApiResponse
from app.services.k8s_service import K8sService

router = APIRouter(prefix="/api/v1/containers", tags=["容器"])
_ENVIRONMENTS = {"test", "pre", "prod"}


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
