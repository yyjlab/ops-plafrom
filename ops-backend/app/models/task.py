from sqlalchemy import Column, Integer, String, DateTime, Text, Float
from sqlalchemy.dialects.mysql import MEDIUMTEXT

from app.db.session import Base
from app.models.base import AuditColumns


class ScheduledTask(AuditColumns, Base):
    __tablename__ = "scheduled_task"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    type = Column(String(20), nullable=False)  # shell, python
    cron = Column(String(100), default="")
    command = Column(String(255), default="")
    content = Column(MEDIUMTEXT, default="")
    description = Column(String(500), default="")
    enabled = Column(Integer, default=1)  # 1=启用, 0=禁用
    notify_on_failure = Column(Integer, default=0)  # 1=失败时通知
    notify_emails = Column(String(1000), default="")
    status = Column(String(20), default="idle")  # idle, running, success, failed, timeout


class TaskLog(AuditColumns, Base):
    __tablename__ = "scheduled_task_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, nullable=False)
    status = Column(String(20), nullable=False)  # success, failed, timeout
    start_time = Column(DateTime, nullable=True)
    end_time = Column(DateTime, nullable=True)
    duration = Column(Float, default=0.0)
    output = Column(Text, default="")
    error_msg = Column(Text, default="")
    trigger_type = Column(String(20), default="scheduled")  # scheduled, manual
    triggered_by = Column(Integer, nullable=True)
    script_sha256 = Column(String(64), default="")
