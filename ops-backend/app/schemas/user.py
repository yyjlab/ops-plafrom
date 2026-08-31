from pydantic import BaseModel


class UserCreate(BaseModel):
    username: str
    password: str
    real_name: str = ""
    role_ids: list[int] = []


class UserUpdate(BaseModel):
    real_name: str = ""
    role_ids: list[int] | None = None


class UserDelete(BaseModel):
    id: int


class UserStatusChange(BaseModel):
    id: int
    is_disabled: int  # 1=启用, 0=禁用


class UserRoleChange(BaseModel):
    id: int
    role_ids: list[int]


class UserPasswordReset(BaseModel):
    password: str
