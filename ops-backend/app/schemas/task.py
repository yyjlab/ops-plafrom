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
