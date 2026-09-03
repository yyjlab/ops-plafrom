from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator


class ApplicationServiceBase(BaseModel):
    service_name: str = Field(min_length=1, max_length=100)
    project_name: str = Field(default="", max_length=100)
    project_owner: str = Field(default="", max_length=100)
    project_group: str = Field(default="", max_length=100)
    repository_url: str = Field(default="", max_length=500)
    jenkins_url: str = Field(default="", max_length=500)
    remark: str = Field(default="", max_length=500)

    @field_validator("repository_url", "jenkins_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        value = value.strip()
        if value and urlparse(value).scheme not in {"http", "https"}:
            raise ValueError("链接必须以 http:// 或 https:// 开头")
        return value


class ApplicationServiceCreate(ApplicationServiceBase):
    pass


class ApplicationServiceUpdate(ApplicationServiceBase):
    pass


class ReleaseServiceTemplateCreate(BaseModel):
    release_type: Literal["frontend", "backend"]
    service_name: str = Field(min_length=1, max_length=200)

    @field_validator("service_name")
    @classmethod
    def normalize_service_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("服务名称不能为空")
        return value


class PreReleaseCreate(BaseModel):
    release_type: str = Field(pattern="^(frontend|backend)$")
    branch: str = Field(default="origin/master", min_length=1, max_length=200)
    interval_seconds: int = Field(ge=0, le=600)
    jobs_content: str = Field(min_length=1, max_length=20000)
    skip_failed_precheck: bool = False
