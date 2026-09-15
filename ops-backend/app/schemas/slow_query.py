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
