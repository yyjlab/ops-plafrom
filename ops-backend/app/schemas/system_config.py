from typing import Literal

from pydantic import BaseModel, Field


class EmailConfigUpdate(BaseModel):
    enabled: bool = False
    host: str = Field(default="", max_length=255)
    port: int = Field(default=465, ge=1, le=65535)
    username: str = Field(default="", max_length=255)
    password: str | None = Field(default=None, max_length=1000)
    clear_password: bool = False
    from_email: str = Field(default="", max_length=255)
    security_mode: Literal["ssl", "starttls", "plain"] = "ssl"


class DingTalkConfigUpdate(BaseModel):
    enabled: bool = False
    webhook: str | None = Field(default=None, max_length=2000)
    secret: str | None = Field(default=None, max_length=1000)
    clear_webhook: bool = False
    clear_secret: bool = False


class SystemConfigUpdate(BaseModel):
    email: EmailConfigUpdate
    dingtalk: DingTalkConfigUpdate
