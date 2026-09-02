import json
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class MQPublishCreate(BaseModel):
    exchange_name: str = Field(default="amq.default", min_length=1, max_length=200)
    routing_key: str = Field(min_length=1, max_length=500)
    headers_json: str = Field(default="{}", max_length=10000)
    payload_mode: Literal["raw", "template"] = "raw"
    message_template: str = Field(default="", max_length=20000)
    messages_content: str = Field(min_length=1, max_length=2_000_000)
    interval_seconds: float = Field(default=0.5, ge=0.1, le=10)
    delivery_mode: Literal[1, 2] = 2

    @field_validator("exchange_name", "routing_key", "headers_json", "message_template", "messages_content")
    @classmethod
    def strip_value(cls, value: str) -> str:
        return value.strip()

    @field_validator("headers_json")
    @classmethod
    def validate_headers(cls, value: str) -> str:
        try:
            parsed = json.loads(value or "{}")
        except json.JSONDecodeError as exc:
            raise ValueError(f"Header 必须是合法 JSON：{exc.msg}") from exc
        if not isinstance(parsed, dict):
            raise ValueError("Header 必须是 JSON 对象")
        return json.dumps(parsed, ensure_ascii=False, separators=(",", ":"))

    @model_validator(mode="after")
    def validate_template(self):
        if self.payload_mode == "template" and not self.message_template:
            raise ValueError("模板消息模式必须填写消息模板")
        return self
