"""Background schedule for platform-managed resource collection jobs."""

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import settings
from app.services.huawei_ecs_service import HuaweiEcsService
from app.services.huawei_idle_service import HuaweiIdleService

logger = logging.getLogger(__name__)
_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")


def _sync_huawei_ecs() -> None:
    try:
        HuaweiEcsService().sync()
    except Exception:
        logger.exception("Scheduled Huawei ECS synchronization failed")


def _sync_huawei_idle_hosts() -> None:
    if not HuaweiIdleService.should_run():
        logger.info("Huawei idle synchronization skipped: last successful collection is still within the interval")
        return
    try:
        HuaweiIdleService().sync()
    except Exception:
        logger.exception("Scheduled Huawei idle synchronization failed")


def start_scheduler() -> None:
    if not settings.huawei_ecs_sync_enabled:
        logger.info("Huawei ECS synchronization is disabled")
        return
    _scheduler.add_job(_sync_huawei_ecs, CronTrigger(hour=1, minute=0), id="huawei_ecs_inventory_sync", replace_existing=True, misfire_grace_time=3600)
    if settings.huawei_idle_sync_enabled:
        _scheduler.add_job(_sync_huawei_idle_hosts, CronTrigger(hour=2, minute=0), id="huawei_idle_host_sync", replace_existing=True, misfire_grace_time=3600)
    if not _scheduler.running:
        _scheduler.start()
    logger.info("Huawei ECS synchronization scheduled daily at 01:00 Asia/Shanghai")
    if settings.huawei_idle_sync_enabled:
        logger.info("Huawei idle host synchronization checks daily at 02:00 Asia/Shanghai and runs every %s days", settings.huawei_idle_sync_interval_days)


def stop_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
