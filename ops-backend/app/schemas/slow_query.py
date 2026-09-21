from datetime import datetime
from typing import Literal

import re

from pydantic import BaseModel, Field, field_validator

GovernanceStatus = Literal["pending", "processing", "resolved", "ignored"]


class SlowQueryManualSyncRequest(BaseModel):
    mode: Literal["recent", "previous_day", "custom", "retry"] = "recent"
    window_start: datetime | None = None
    window_end: datetime | None = None
    retry_run_id: int | None = Field(default=None, ge=1)


class SlowQueryGovernanceUpdate(BaseModel):
    status: GovernanceStatus
    owner: str = Field(default="", max_length=100)
    project_group: str = Field(default="", max_length=100)
    remark: str = Field(default="", max_length=500)


class SlowQueryExportRequest(BaseModel):
    days: int = Field(default=7, ge=1, le=30)
    instance_id: str = Field(default="", max_length=128)
    database_name: str = Field(default="", max_length=128)
    project_group: str = Field(default="", max_length=100)
    status: GovernanceStatus | Literal[""] = ""
    keyword: str = Field(default="", max_length=200)
    active_days_min: int = Field(default=0, ge=0, le=30)
    rank_by: Literal["total_time", "count", "max_time", "rows", "killed", "active_days"] = "total_time"
    sort_order: Literal["asc", "desc"] = "desc"


class SlowQueryWeeklyReportConfigUpdate(BaseModel):
    weekly_report_recipients: str = Field(default="", max_length=1000)
    weekly_report_day: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"] = "mon"
    weekly_report_time: str = Field(default="10:00", max_length=5)

    @field_validator("weekly_report_recipients")
    @classmethod
    def validate_recipients(cls, value: str) -> str:
        addresses = [item.strip() for item in re.split(r"[,;\s]+", value) if item.strip()]
        if any(not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", item) for item in addresses):
            raise ValueError("慢 SQL 周报收件邮箱格式不正确，请用逗号分隔多个邮箱")
        return ",".join(addresses)

    @field_validator("weekly_report_time")
    @classmethod
    def validate_report_time(cls, value: str) -> str:
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("慢 SQL 周报发送时间格式应为 HH:MM")
        return value
