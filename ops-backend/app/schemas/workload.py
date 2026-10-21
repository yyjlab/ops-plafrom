import re

from pydantic import BaseModel, Field, field_validator


_DEPLOYMENT_NAME = re.compile(r"^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$")


class WorkloadConfirmation(BaseModel):
    confirmation_name: str = Field(min_length=1, max_length=253)

    @field_validator("confirmation_name")
    @classmethod
    def validate_confirmation_name(cls, value: str) -> str:
        value = value.strip()
        if not _DEPLOYMENT_NAME.fullmatch(value):
            raise ValueError("服务名格式无效")
        return value


class WorkloadScaleRequest(WorkloadConfirmation):
    target_replicas: int = Field(ge=1)


class WorkloadImageRequest(WorkloadConfirmation):
    container_name: str = Field(min_length=1, max_length=253, pattern=r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")
    expected_image: str = Field(min_length=1, max_length=1000)
    resource_version: str = Field(min_length=1, max_length=128)
    deployment_uid: str = Field(min_length=1, max_length=128)
    target_tag: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}$")
    target_digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("请填写版本切换原因")
        return value
