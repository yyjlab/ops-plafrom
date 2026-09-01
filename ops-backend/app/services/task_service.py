"""APScheduler-based task scheduler. Imported as a module-level singleton."""

import hashlib
import logging
import os
import shlex
import subprocess
import tempfile
import threading
from typing import TYPE_CHECKING

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from app.core.config import settings
from app.core.timezone import beijing_now

if TYPE_CHECKING:
    from app.models.task import ScheduledTask

logger = logging.getLogger(__name__)
_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
_SCRIPT_PATH_PLACEHOLDER = "${script_path}"
_DEFAULT_COMMANDS = {"shell": "bash ${script_path}", "python": "python ${script_path}"}


def default_command(task_type: str) -> str:
    return _DEFAULT_COMMANDS.get(task_type, "")


def build_cron_trigger(cron: str) -> CronTrigger:
    parts = cron.strip().split()
    if len(parts) != 5:
        raise ValueError("Cron 表达式必须是 5 段：分钟 小时 日 月 星期")
    minute, hour, day, month, day_of_week = parts
    return CronTrigger(
        minute=minute,
        hour=hour,
        day=day,
        month=month,
        day_of_week=day_of_week,
        timezone="Asia/Shanghai",
    )


def validate_cron(cron: str) -> None:
    if cron.strip():
        build_cron_trigger(cron)


def start_scheduler() -> None:
    _load_enabled_tasks()
    if not _scheduler.running:
        _scheduler.start()


def stop_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)


def add_job(task: "ScheduledTask") -> None:
    if not task.cron:
        return
    try:
        trigger = build_cron_trigger(task.cron)
        _scheduler.add_job(
            func=_execute_task,
            trigger=trigger,
            args=[task.id, task.type, task.command, task.content],
            id=str(task.id),
            replace_existing=True,
        )
    except Exception:
        logger.exception("Failed to schedule task id=%s cron=%s", task.id, task.cron)


def remove_job(task_id: int) -> None:
    try:
        _scheduler.remove_job(str(task_id))
    except Exception:
        pass


def _load_enabled_tasks() -> None:
    from app.db.session import SessionLocal
    from app.models.task import ScheduledTask

    db = SessionLocal()
    try:
        tasks = (
            db.query(ScheduledTask)
            .filter(ScheduledTask.enabled == 1, ScheduledTask.cron != "")
            .all()
        )
        for task in tasks:
            add_job(task)
    finally:
        db.close()


def run_task_now(task_id: int, triggered_by: int | None = None) -> None:
    """Run a task once in a background thread and return control to the API."""
    from app.db.session import SessionLocal
    from app.models.task import ScheduledTask

    db = SessionLocal()
    try:
        task = db.query(ScheduledTask).filter(ScheduledTask.id == task_id).first()
        if not task:
            raise ValueError("任务不存在")
        task_type, command, content = task.type, task.command, task.content
    finally:
        db.close()
    threading.Thread(
        target=_execute_task,
        args=(task_id, task_type, command, content, "manual", triggered_by),
        daemon=True,
    ).start()


def _execute_task(
    task_id: int,
    task_type: str,
    command: str,
    content: str,
    trigger_type: str = "scheduled",
    triggered_by: int | None = None,
) -> None:
    from app.db.session import SessionLocal
    from app.models.task import ScheduledTask, TaskLog

    db = SessionLocal()
    start = beijing_now()
    output = ""
    error_msg = ""
    status = "success"
    notification = None
    script_sha256 = hashlib.sha256(content.encode("utf-8")).hexdigest()
    script_path = ""

    try:
        task = db.query(ScheduledTask).filter(ScheduledTask.id == task_id).first()
        if task:
            task.status = "running"
            db.commit()

        suffix = {"shell": ".sh", "python": ".py"}.get(task_type)
        if not suffix:
            error_msg = f"不支持的任务类型: {task_type}"
            status = "failed"
        else:
            execution_command = command or default_command(task_type)
            if _SCRIPT_PATH_PLACEHOLDER not in execution_command:
                raise ValueError("执行命令必须包含 ${script_path}")
            with tempfile.NamedTemporaryFile(mode="w", suffix=suffix, encoding="utf-8", delete=False, newline="\n") as script_file:
                script_file.write(content)
                script_path = script_file.name
            command_parts = shlex.split(execution_command)
            command_parts = [part.replace(_SCRIPT_PATH_PLACEHOLDER, script_path) for part in command_parts]
            result = subprocess.run(
                command_parts,
                shell=False,
                capture_output=True,
                text=True,
                timeout=settings.task_timeout_seconds,
            )
            output = result.stdout
            if result.returncode != 0:
                error_msg = result.stderr
                status = "failed"

    except subprocess.TimeoutExpired:
        status = "timeout"
        error_msg = f"任务执行超时（{settings.task_timeout_seconds}秒）"
    except Exception as exc:
        status = "failed"
        error_msg = str(exc)
    finally:
        end = beijing_now()
        duration = (end - start).total_seconds()

        log = TaskLog(
            task_id=task_id,
            status=status,
            start_time=start,
            end_time=end,
            duration=round(duration, 2),
            output=output[:10000],
            error_msg=error_msg[:2000],
            trigger_type=trigger_type,
            triggered_by=triggered_by,
            script_sha256=script_sha256,
            create_user=triggered_by,
            update_user=triggered_by,
        )
        db.add(log)

        task = db.query(ScheduledTask).filter(ScheduledTask.id == task_id).first()
        if task:
            task.status = status
            task.update_time = end
            if status in {"failed", "timeout"} and task.notify_on_failure:
                notification = {
                    "task_id": task.id,
                    "task_name": task.name,
                    "status": status,
                    "trigger_type": trigger_type,
                    "end_time": end.strftime("%Y-%m-%d %H:%M:%S"),
                    "error_msg": error_msg,
                    "recipients": [item.strip() for item in (task.notify_emails or "").split(",") if item.strip()],
                }

        try:
            db.commit()
            if notification:
                from app.services.notification_service import send_task_failure_notification

                threading.Thread(target=send_task_failure_notification, args=(notification,), daemon=True, name=f"task-notify-{task_id}").start()
        finally:
            if script_path and os.path.exists(script_path):
                os.unlink(script_path)
            db.close()
