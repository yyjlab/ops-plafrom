import threading
import logging

from fastapi import APIRouter, Depends, Query

from app.core.deps import require_system_admin
from app.schemas.common import ApiResponse
from app.services.resource_service import ResourceService
from app.services.huawei_ecs_service import HuaweiEcsService
from app.services.huawei_idle_service import HuaweiIdleService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/resources", tags=["资源"])


def _service() -> ResourceService:
    return ResourceService()


@router.get("/servers")
def list_servers(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200), keyword: str = Query(""), _=Depends(require_system_admin)):
    try:
        return ApiResponse.ok(data=_service().list_servers(page=page, page_size=page_size, keyword=keyword))
    except Exception as exc:
        return ApiResponse.error(str(exc))


@router.post("/servers/sync")
def sync_servers(_=Depends(require_system_admin)):
    collector = HuaweiEcsService()
    try:
        collector.validate_settings()
    except (ValueError, RuntimeError) as exc:
        logger.warning("Huawei ECS manual sync rejected: %s", exc)
        return ApiResponse.error(str(exc))

    def run_sync() -> None:
        try:
            logger.info("Huawei ECS manual sync started")
            result = collector.sync()
            logger.info("Huawei ECS manual sync finished: %s", result)
        except Exception:
            logger.exception("Huawei ECS manual sync failed")

    threading.Thread(target=run_sync, name="huawei-ecs-sync", daemon=True).start()
    return ApiResponse.ok(msg="华为云 ECS 同步已启动，请稍后刷新列表")


@router.get("/idle-servers")
def list_idle_servers(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200), criterion: str = Query("memory", pattern="^(cpu|memory)$"), _=Depends(require_system_admin)):
    try:
        return ApiResponse.ok(data=_service().list_idle_servers(page=page, page_size=page_size, criterion=criterion))
    except Exception as exc:
        return ApiResponse.error(str(exc))


@router.get("/idle-servers/missing-metrics")
def list_missing_idle_metrics(_=Depends(require_system_admin)):
    try:
        return ApiResponse.ok(data=_service().list_missing_idle_metrics())
    except Exception as exc:
        return ApiResponse.error(str(exc))


@router.post("/idle-servers/{resource_id}/confirm")
def confirm_idle_server(resource_id: int, current_user=Depends(require_system_admin)):
    try:
        _service().confirm_idle_server(resource_id, current_user.id)
        return ApiResponse.ok(msg="闲置主机已确认")
    except Exception as exc:
        return ApiResponse.error(str(exc))
@router.post("/idle-servers/sync")
def sync_idle_servers(_=Depends(require_system_admin)):
    collector = HuaweiIdleService()
    try:
        collector.validate_settings()
    except (ValueError, RuntimeError) as exc:
        logger.warning("Huawei idle manual sync rejected: %s", exc)
        return ApiResponse.error(str(exc))

    def run_sync() -> None:
        try:
            logger.info("Huawei idle manual sync started")
            result = collector.sync()
            logger.info("Huawei idle manual sync finished: %s", result)
        except Exception:
            logger.exception("Huawei idle manual sync failed")

    threading.Thread(target=run_sync, name="huawei-idle-sync", daemon=True).start()
    return ApiResponse.ok(msg="闲置主机监控同步已启动，请稍后刷新列表")
