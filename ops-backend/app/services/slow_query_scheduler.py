"""Daily scheduler for Huawei LTS slow-query synchronization."""

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import settings
from app.db.session import SessionLocal
from app.services.notification_service import send_slow_query_weekly_report
from app.services.slow_query_service import SlowQueryReportService, SlowQuerySyncService
from app.services.system_config_service import get_slow_query_weekly_report_config

logger = logging.getLogger(__name__)
_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")


def _sync_previous_day() -> None:
    try:
        SlowQuerySyncService().sync_previous_day()
    except Exception:
        logger.exception("Scheduled LTS slow-query synchronization failed")


def _send_weekly_governance_report() -> None:
    try:
        report = SlowQueryReportService().weekly_project_group_distribution()
        send_slow_query_weekly_report(report)
    except Exception:
        logger.exception("Scheduled slow-query weekly governance report failed")


def schedule_weekly_governance_report(config: dict | None = None) -> None:
    if config is None:
        db = SessionLocal()
        try:
            config = get_slow_query_weekly_report_config(db)
        finally:
            db.close()
    day = config["weekly_report_day"]
    hour, minute = (int(value) for value in config["weekly_report_time"].split(":"))
    _scheduler.add_job(
        _send_weekly_governance_report,
        CronTrigger(day_of_week=day, hour=hour, minute=minute, timezone="Asia/Shanghai"),
        id="slow_query_weekly_governance_report",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
    )
    logger.info("Slow-query weekly governance report scheduled: day=%s time=%02d:%02d Asia/Shanghai", day, hour, minute)


def start_scheduler() -> None:
    recovered = SlowQuerySyncService.recover_interrupted_runs()
    if recovered:
        logger.warning("Marked %s interrupted slow-query sync runs as failed", recovered)
    if settings.huawei_lts_slow_query_enabled:
        _scheduler.add_job(
            _sync_previous_day,
            CronTrigger(hour=4, minute=0, timezone="Asia/Shanghai"),
            id="huawei_lts_slow_query_sync",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=3600,
        )
    else:
        logger.info("Huawei LTS slow-query synchronization is disabled")
    schedule_weekly_governance_report()
    if not _scheduler.running:
        _scheduler.start()


def stop_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
