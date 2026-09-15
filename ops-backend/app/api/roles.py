from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_system_admin
from app.models.user import Role
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/api/v1/system/roles", tags=["系统管理 - 角色"])
BUILT_IN_ROLES = ("system_admin", "normal_user")


@router.get("")
def list_roles(db: Session = Depends(get_db), _=Depends(require_system_admin)):
    roles = db.query(Role).filter(Role.name.in_(BUILT_IN_ROLES)).order_by(Role.id.asc()).all()
    return ApiResponse.ok(data=[{
        "id": role.id,
        "name": role.name,
        "description": role.description or "",
        "user_count": len(role.users),
        "built_in": True,
        "permissions": ["全部模块与操作"] if role.name == "system_admin" else [
            "应用：服务台账与发布看板",
            "容器：测试、预发与生产环境",
            "数据库：慢 SQL 查看与治理维护",
        ],
    } for role in roles])
