import re

from pydantic import BaseModel, Field, field_validator

_TASK_TYPES = {"shell", "python"}
_SCRIPT_PATH_PLACEHOLDER = "${script_path}"


class TaskBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: str
    cron: str = Field(default="", max_length=100)
    command: str = Field(default="", max_length=255)
    content: str = Field(min_length=1, max_length=1024 * 1024)
    description: str = Field(default="", max_length=500)
    enabled: int = 1
    notify_on_failure: int = 0
    notify_emails: str = Field(default="", max_length=1000)

    @field_validator("type")
    @classmethod
    def validate_task_type(cls, value: str) -> str:
        if value not in _TASK_TYPES:
            raise ValueError("任务类型仅支持 shell 或 python")
        return value

    @field_validator("command")
    @classmethod
    def validate_command(cls, value: str) -> str:
        if value and _SCRIPT_PATH_PLACEHOLDER not in value:
            raise ValueError("执行命令必须包含 ${script_path}")
        return value

    @field_validator("notify_emails")
    @classmethod
    def validate_notify_emails(cls, value: str) -> str:
        addresses = [item.strip() for item in re.split(r"[,;\s]+", value) if item.strip()]
        if any(not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", item) for item in addresses):
            raise ValueError("收件邮箱格式不正确，请用逗号分隔多个邮箱")
        return ",".join(addresses)


class TaskCreate(TaskBase):
    pass


class TaskUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    type: str | None = None
    cron: str | None = Field(default=None, max_length=100)
    command: str | None = Field(default=None, max_length=255)
    content: str | None = Field(default=None, min_length=1, max_length=1024 * 1024)
    description: str | None = Field(default=None, max_length=500)
    enabled: int | None = None
    notify_on_failure: int | None = None
    notify_emails: str | None = Field(default=None, max_length=1000)

    @field_validator("type")
    @classmethod
    def validate_task_type(cls, value: str | None) -> str | None:
        if value is not None and value not in _TASK_TYPES:
            raise ValueError("任务类型仅支持 shell 或 python")
        return value

    @field_validator("command")
    @classmethod
    def validate_command(cls, value: str | None) -> str | None:
        if value and _SCRIPT_PATH_PLACEHOLDER not in value:
            raise ValueError("执行命令必须包含 ${script_path}")
        return value

    @field_validator("notify_emails")
    @classmethod
    def validate_notify_emails(cls, value: str | None) -> str | None:
        if value is None:
            return value
        addresses = [item.strip() for item in re.split(r"[,;\s]+", value) if item.strip()]
        if any(not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", item) for item in addresses):
            raise ValueError("收件邮箱格式不正确，请用逗号分隔多个邮箱")
        return ",".join(addresses)
