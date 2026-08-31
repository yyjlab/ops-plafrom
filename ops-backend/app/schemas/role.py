from pydantic import BaseModel


class RoleCreate(BaseModel):
    name: str
    description: str = ""


class RoleUpdate(BaseModel):
    name: str
    description: str = ""


class RoleAssignUsers(BaseModel):
    user_ids: list[int]
