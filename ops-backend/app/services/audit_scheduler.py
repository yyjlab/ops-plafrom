"""Background cleanup for platform audit data."""

import logging
from datetime import timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import settings
from app.core.timezone import beijing_now
from app.db.session import SessionLocal
from app.models.audit import OperationLog

logger = logging.getLogger(__name__)
_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")


def cleanup_operation_logs() -> int:
    cutoff = beijing_now() - timedelta(days=settings.operation_log_retention_days)
    db = SessionLocal()
    try:
        deleted = db.query(OperationLog).filter(OperationLog.create_time < cutoff).delete(synchronize_session=False)
        db.commit()
        logger.info("Operation log cleanup completed: retention_days=%s deleted=%s", settings.operation_log_retention_days, deleted)
        return deleted
    except Exception:
        db.rollback()
        logger.exception("Operation log cleanup failed")
        return 0
    finally:
        db.close()


def start_scheduler() -> None:
    if not settings.operation_log_cleanup_enabled:
        logger.info("Operation log cleanup is disabled")
        return
    _scheduler.add_job(cleanup_operation_logs, CronTrigger(hour=3, minute=30), id="operation_log_cleanup", replace_existing=True, misfire_grace_time=3600)
    if not _scheduler.running:
        _scheduler.start()
    logger.info("Operation log cleanup scheduled daily at 03:30 Asia/Shanghai, retention_days=%s", settings.operation_log_retention_days)


def stop_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
