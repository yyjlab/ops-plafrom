from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.session import get_db


def get_current_user(
    x_token: str = Header(default="", alias="X-Token"),
    db: Session = Depends(get_db),
):
    from app.models.user import User  # avoid circular import at module level

    if not x_token:
        raise HTTPException(status_code=401, detail="未提供认证令牌")
    user_id = decode_access_token(x_token)
    if not user_id:
        raise HTTPException(status_code=401, detail="无效或过期的令牌")
    user = db.query(User).filter(User.id == int(user_id), User.is_disabled == 1).first()
    if not user:
        raise HTTPException(status_code=401, detail="用户不存在或已被禁用")
    return user


def require_system_admin(current_user=Depends(get_current_user)):
    role_names = [r.name for r in current_user.roles]
    if "system_admin" not in role_names:
        raise HTTPException(status_code=403, detail="需要系统管理员权限")
    return current_user


def require_slow_query_access(current_user=Depends(get_current_user)):
    role_names = {role.name for role in current_user.roles}
    if not role_names.intersection({"system_admin", "normal_user"}):
        raise HTTPException(status_code=403, detail="需要开发人员或系统管理员权限")
    return current_user


# 兼容旧模块的依赖名，业务接口统一使用 require_system_admin。
require_admin = require_system_admin
