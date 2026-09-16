from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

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
