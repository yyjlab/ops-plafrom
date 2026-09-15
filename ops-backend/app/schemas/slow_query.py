from pydantic import BaseModel, Field


class SlowQueryGovernanceUpdate(BaseModel):
    status: str = Field(pattern="^(pending|processing|resolved|ignored)$")
    owner: str = Field(default="", max_length=100)
    project_group: str = Field(default="", max_length=100)
    remark: str = Field(default="", max_length=500)
