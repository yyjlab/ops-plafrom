import hashlib
import hmac
import logging
import secrets
from urllib.parse import unquote, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, get_db
from app.core.security import create_access_token, create_temporary_token, decode_temporary_token, hash_password, verify_password
from app.core.timezone import beijing_now
from app.models.user import Role, User
from app.schemas.auth import LoginRequest
from app.schemas.common import ApiResponse
from app.services import dingtalk_auth_service

router = APIRouter(prefix="/api/v1/auth", tags=["认证"])
logger = logging.getLogger(__name__)
_DINGTALK_STATE_COOKIE = "ops_dingtalk_state"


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


@router.get("/dingtalk/authorize")
def dingtalk_authorize(
    redirect: str = Query("/"),
):
    state = create_temporary_token({
        "purpose": "dingtalk_login",
        "redirect": _safe_redirect(redirect),
    }, settings.dingtalk_login_state_ttl_seconds)
    try:
        response = RedirectResponse(dingtalk_auth_service.build_authorize_url(state), status_code=302)
    except dingtalk_auth_service.DingTalkAuthError:
        return _login_redirect(dingtalk_error="not_configured")
    response.set_cookie(
        _DINGTALK_STATE_COOKIE,
        state,
        max_age=settings.dingtalk_login_state_ttl_seconds,
        httponly=True,
        secure=settings.app_env == "prod",
        samesite="lax",
        path="/api/v1/auth/dingtalk",
    )
    return response


@router.get("/dingtalk/callback")
def dingtalk_callback(
    request: Request,
    code: str = Query(""),
    state: str = Query(""),
    db: Session = Depends(get_db),
):
    cookie_state = request.cookies.get(_DINGTALK_STATE_COOKIE, "")
    if not state or not cookie_state or not hmac.compare_digest(state, cookie_state):
        return _clear_state_cookie(_login_redirect(dingtalk_error="invalid_state"))
    state_data = decode_temporary_token(state)
    if not state_data or state_data.get("purpose") != "dingtalk_login":
        return _clear_state_cookie(_login_redirect(dingtalk_error="invalid_state"))
    try:
        identity = dingtalk_auth_service.exchange_code(code)
        response = _login_with_dingtalk_identity(request, db, state_data, identity)
    except dingtalk_auth_service.DingTalkAuthError as exc:
        logger.warning("DingTalk callback failed: reason=%s", exc.reason)
        response = _login_redirect(dingtalk_error=exc.reason)
    return _clear_state_cookie(response)


def _login_with_dingtalk_identity(request: Request, db: Session, state_data: dict, identity: dict) -> RedirectResponse:
    union_id = identity["union_id"]
    user = db.query(User).filter(User.dingtalk_union_id == union_id).first()
    if not user:
        user = _create_dingtalk_user(db, union_id, identity.get("name", ""))
        if not user:
            return _login_redirect(dingtalk_error="authorize_failed")
    if user.is_disabled == 0:
        return _login_redirect(dingtalk_error="disabled")
    user.last_login_time = beijing_now()
    user.last_login_ip = request.client.host if request.client else ""
    user.update_user = user.id
    db.commit()
    request.state.audit_user_id = user.id
    request.state.audit_username = user.username
    return _login_redirect(
        dingtalk_token=create_access_token(user.id),
        redirect=_safe_redirect(str(state_data.get("redirect") or "/")),
    )


def _create_dingtalk_user(db: Session, union_id: str, display_name: str) -> User | None:
    normal_role = db.query(Role).filter(Role.name == "normal_user").first()
    if not normal_role:
        logger.error("DingTalk login cannot create user: normal_user role is missing")
        return None

    username = f"ding_{hashlib.sha256(union_id.encode('utf-8')).hexdigest()[:16]}"
    user = User(
        username=username,
        password=hash_password(secrets.token_urlsafe(32)),
        real_name=display_name[:50],
        dingtalk_union_id=union_id,
        roles=[normal_role],
        is_disabled=1,
    )
    try:
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        # Concurrent callbacks for the same identity should converge on one account.
        return db.query(User).filter(User.dingtalk_union_id == union_id).first()


def _login_redirect(**params: str) -> RedirectResponse:
    redirect_uri = urlsplit(settings.dingtalk_login_redirect_uri)
    login_path = f"/login?{urlencode(params)}"
    if not redirect_uri.scheme or not redirect_uri.netloc:
        return RedirectResponse(f"/#{login_path}" if "dingtalk_token" in params else login_path, status_code=302)
    base_url = urlunsplit((redirect_uri.scheme, redirect_uri.netloc, "/", "", ""))
    return RedirectResponse(f"{base_url}#{login_path}" if "dingtalk_token" in params else f"{base_url.rstrip('/')}{login_path}", status_code=302)


def _clear_state_cookie(response: RedirectResponse) -> RedirectResponse:
    response.delete_cookie(_DINGTALK_STATE_COOKIE, path="/api/v1/auth/dingtalk")
    return response


def _safe_redirect(value: str) -> str:
    # Decode twice so encoded backslashes cannot turn an internal route into a
    # protocol-relative URL once the browser handles the route value.
    candidate = value
    for _ in range(2):
        decoded = unquote(candidate)
        if decoded == candidate:
            break
        candidate = decoded
    parsed = urlsplit(candidate)
    if (
        not parsed.path.startswith("/")
        or parsed.path.startswith("//")
        or parsed.scheme
        or parsed.netloc
        or "\\" in candidate
        or any(ord(char) < 32 for char in candidate)
    ):
        return "/"
    return value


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
