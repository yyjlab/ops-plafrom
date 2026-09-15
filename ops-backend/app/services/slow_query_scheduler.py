"""Daily scheduler for Huawei LTS slow-query synchronization."""

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import settings
from app.services.slow_query_service import SlowQuerySyncService

logger = logging.getLogger(__name__)
_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")


def _sync_previous_day() -> None:
    try:
        SlowQuerySyncService().sync_previous_day()
    except Exception:
        logger.exception("Scheduled LTS slow-query synchronization failed")


def start_scheduler() -> None:
    recovered = SlowQuerySyncService.recover_interrupted_runs()
    if recovered:
        logger.warning("Marked %s interrupted slow-query sync runs as failed", recovered)
    if not settings.huawei_lts_slow_query_enabled:
        logger.info("Huawei LTS slow-query synchronization is disabled")
        return
    _scheduler.add_job(
        _sync_previous_day,
        CronTrigger(hour=4, minute=0, timezone="Asia/Shanghai"),
        id="huawei_lts_slow_query_sync",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
    )
    if not _scheduler.running:
        _scheduler.start()
    logger.info("Huawei LTS slow-query synchronization scheduled daily at 04:00 Asia/Shanghai")


def stop_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
