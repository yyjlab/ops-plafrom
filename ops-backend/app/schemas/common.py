from typing import Any, Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    code: str = "0000"
    msg: str = "success"
    data: T | None = None

    @classmethod
    def ok(cls, data: Any = None, msg: str = "success") -> "ApiResponse":
        return cls(code="0000", msg=msg, data=data)

    @classmethod
    def error(cls, msg: str, code: str = "5000") -> "ApiResponse":
        return cls(code=code, msg=msg, data=None)
