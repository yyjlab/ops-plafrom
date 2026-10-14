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
