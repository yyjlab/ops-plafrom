from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_system_admin
from app.core.security import hash_password
from app.core.timezone import format_datetime
from app.models.user import Role, User
from app.schemas.common import ApiResponse
from app.schemas.user import UserCreate, UserPasswordReset, UserUpdate

router = APIRouter(prefix="/api/v1/system/users", tags=["系统管理 - 用户"])
_ROLE_NAMES = ("system_admin", "normal_user")


def _user_dict(user: User) -> dict:
    return {"id": user.id, "username": user.username, "display_name": user.real_name or "", "is_active": user.is_disabled == 1, "role_ids": [role.id for role in user.roles], "roles": [role.name for role in user.roles], "last_login_time": format_datetime(user.last_login_time), "create_time": format_datetime(user.create_time)}


def _roles_for_ids(db: Session, role_ids: list[int]) -> list[Role]:
    roles = db.query(Role).filter(Role.id.in_(role_ids), Role.name.in_(_ROLE_NAMES)).all()
    if len(roles) != len(set(role_ids)):
        raise ValueError("只能分配系统管理员或普通用户角色")
    return roles


@router.get("")
def list_users(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200), keyword: str = Query(""), db: Session = Depends(get_db), _=Depends(require_system_admin)):
    query = db.query(User)
    if keyword:
        query = query.filter(User.username.contains(keyword) | User.real_name.contains(keyword))
    total = query.count()
    records = query.order_by(User.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ApiResponse.ok(data={"total": total, "items": [_user_dict(item) for item in records]})


@router.post("")
def create_user(data: UserCreate, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    if db.query(User).filter(User.username == data.username).first():
        return ApiResponse.error("用户名已存在")
    try:
        roles = _roles_for_ids(db, data.role_ids) if data.role_ids else []
    except ValueError as exc:
        return ApiResponse.error(str(exc))
    if not roles:
        role = db.query(Role).filter(Role.name == "normal_user").first()
        roles = [role] if role else []
    user = User(username=data.username, password=hash_password(data.password), real_name=data.real_name, roles=roles, is_disabled=1, create_user=current_user.id, update_user=current_user.id)
    db.add(user)
    db.commit()
    db.refresh(user)
    return ApiResponse.ok(data=_user_dict(user), msg="用户已创建")


@router.put("/{user_id}")
def update_user(user_id: int, data: UserUpdate, db: Session = Depends(get_db), _=Depends(require_system_admin)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return ApiResponse.error("用户不存在")
    user.real_name = data.real_name
    if data.role_ids is not None:
        try:
            user.roles = _roles_for_ids(db, data.role_ids)
        except ValueError as exc:
            return ApiResponse.error(str(exc))
    user.update_user = _.id
    db.commit()
    return ApiResponse.ok(data=_user_dict(user), msg="用户已更新")


@router.post("/{user_id}/status")
def change_status(user_id: int, is_active: bool, db: Session = Depends(get_db), _=Depends(require_system_admin)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return ApiResponse.error("用户不存在")
    if user.id == _.id and not is_active:
        return ApiResponse.error("不能停用当前登录账号")
    user.is_disabled = 1 if is_active else 0
    user.update_user = _.id
    db.commit()
    return ApiResponse.ok(msg="账号状态已更新")


@router.post("/{user_id}/password")
def reset_password(user_id: int, data: UserPasswordReset, db: Session = Depends(get_db), _=Depends(require_system_admin)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return ApiResponse.error("用户不存在")
    user.password = hash_password(data.password)
    user.update_user = _.id
    db.commit()
    return ApiResponse.ok(msg="密码已重置")


@router.delete("/{user_id}")
def delete_user(user_id: int, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return ApiResponse.error("用户不存在")
    if user.id == current_user.id or any(role.name == "system_admin" for role in user.roles):
        return ApiResponse.error("不能删除系统管理员账号")
    db.delete(user)
    db.commit()
    return ApiResponse.ok(msg="用户已删除")
