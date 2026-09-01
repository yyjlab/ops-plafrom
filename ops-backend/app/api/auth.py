from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.core.security import create_access_token, verify_password
from app.core.timezone import beijing_now
from app.models.user import User
from app.schemas.auth import LoginRequest
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/api/v1/auth", tags=["认证"])


@router.post("/login")
def login(data: LoginRequest, request: Request, db: Session = Depends(get_db)):
    # Login requests do not carry a token yet. Keep the attempted account on
    # the request so the audit middleware can still record the actor.
    request.state.audit_username = data.username
    user = db.query(User).filter(User.username == data.username).first()
    if not user or not verify_password(data.password, user.password):
        return ApiResponse.error("用户名或密码错误")
    if user.is_disabled == 0:
        return ApiResponse.error("账号已被禁用，请联系系统管理员")
    user.last_login_time = beijing_now()
    user.last_login_ip = request.client.host if request.client else ""
    user.update_user = user.id
    db.commit()
    request.state.audit_user_id = user.id
    return ApiResponse.ok(data={"token": create_access_token(user.id)})


@router.get("/profile")
def profile(current_user: User = Depends(get_current_user)):
    return ApiResponse.ok(data={
        "id": current_user.id,
        "username": current_user.username,
        "display_name": current_user.real_name or current_user.username,
        "roles": [role.name for role in current_user.roles],
    })


@router.post("/logout")
def logout(_: User = Depends(get_current_user)):
    return ApiResponse.ok(msg="已退出登录")
