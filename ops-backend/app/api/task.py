from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_system_admin
from app.core.timezone import format_datetime
from app.models.task import ScheduledTask, TaskLog
from app.schemas.common import ApiResponse
from app.schemas.task import TaskCreate, TaskUpdate
from app.services import task_service
from app.services.system_config_service import notification_channel_available

router = APIRouter(prefix="/api/v1/tasks", tags=["任务计划"])


def _task_dict(task: ScheduledTask) -> dict:
    return {"id": task.id, "name": task.name, "type": task.type, "cron": task.cron or "", "command": task.command or task_service.default_command(task.type), "content": task.content or "", "description": task.description or "", "enabled": task.enabled, "notify_on_failure": task.notify_on_failure, "notify_emails": task.notify_emails or "", "status": task.status or "idle", "create_user": task.create_user, "create_time": format_datetime(task.create_time), "update_user": task.update_user, "update_time": format_datetime(task.update_time)}


def _log_dict(log: TaskLog) -> dict:
    return {"id": log.id, "task_id": log.task_id, "status": log.status, "start_time": format_datetime(log.start_time), "end_time": format_datetime(log.end_time), "duration": log.duration, "output": log.output or "", "error_message": log.error_msg or "", "trigger_type": log.trigger_type or "scheduled", "triggered_by": log.triggered_by, "script_sha256": log.script_sha256 or "", "create_time": format_datetime(log.create_time)}


@router.get("")
def list_tasks(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200), keyword: str = Query(""), enabled: int | None = Query(None), db: Session = Depends(get_db), _=Depends(require_system_admin)):
    query = db.query(ScheduledTask)
    if keyword:
        query = query.filter(ScheduledTask.name.contains(keyword))
    if enabled is not None:
        query = query.filter(ScheduledTask.enabled == enabled)
    total = query.count()
    records = query.order_by(ScheduledTask.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ApiResponse.ok(data={"total": total, "items": [_task_dict(item) for item in records]})


@router.post("")
def create_task(data: TaskCreate, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    try:
        task_service.validate_cron(data.cron or "")
    except ValueError as exc:
        return ApiResponse.error(str(exc))
    if data.notify_on_failure and not notification_channel_available(db, [item for item in data.notify_emails.split(",") if item]):
        return ApiResponse.error("失败通知已开启，但未配置可用的收件邮箱 SMTP 或钉钉机器人")
    task = ScheduledTask(**data.model_dump(), create_user=current_user.id, update_user=current_user.id)
    db.add(task)
    db.commit()
    db.refresh(task)
    if task.enabled and task.cron:
        task_service.add_job(task)
    return ApiResponse.ok(data=_task_dict(task), msg="任务已创建")


@router.put("/{task_id}")
def update_task(task_id: int, data: TaskUpdate, db: Session = Depends(get_db), _=Depends(require_system_admin)):
    task = db.query(ScheduledTask).filter(ScheduledTask.id == task_id).first()
    if not task:
        return ApiResponse.error("任务不存在")
    values = data.model_dump(exclude_none=True)
    if "cron" in values:
        try:
            task_service.validate_cron(values["cron"] or "")
        except ValueError as exc:
            return ApiResponse.error(str(exc))
    for field, value in values.items():
        setattr(task, field, value)
    if ("notify_on_failure" in values or "notify_emails" in values) and task.notify_on_failure and not notification_channel_available(db, [item for item in (task.notify_emails or "").split(",") if item]):
        return ApiResponse.error("失败通知已开启，但未配置可用的收件邮箱 SMTP 或钉钉机器人")
    task.update_user = _.id
    db.commit()
    db.refresh(task)
    task_service.remove_job(task.id)
    if task.enabled and task.cron:
        task_service.add_job(task)
    return ApiResponse.ok(data=_task_dict(task), msg="任务已更新")


@router.post("/{task_id}/run")
def run_task(task_id: int, current_user=Depends(require_system_admin)):
    try:
        task_service.run_task_now(task_id, current_user.id)
    except ValueError as exc:
        return ApiResponse.error(str(exc))
    return ApiResponse.ok(msg="任务已开始执行")


@router.delete("/{task_id}")
def delete_task(task_id: int, db: Session = Depends(get_db), _=Depends(require_system_admin)):
    task = db.query(ScheduledTask).filter(ScheduledTask.id == task_id).first()
    if not task:
        return ApiResponse.error("任务不存在")
    task_service.remove_job(task.id)
    db.delete(task)
    db.commit()
    return ApiResponse.ok(msg="任务已删除")


@router.get("/logs")
def list_logs(task_id: int | None = Query(None), status: str = Query(""), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200), db: Session = Depends(get_db), _=Depends(require_system_admin)):
    query = db.query(TaskLog)
    if task_id:
        query = query.filter(TaskLog.task_id == task_id)
    if status:
        query = query.filter(TaskLog.status == status)
    total = query.count()
    records = query.order_by(TaskLog.create_time.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ApiResponse.ok(data={"total": total, "items": [_log_dict(item) for item in records]})
