import json
import logging
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.core.config import settings

logger = logging.getLogger(__name__)

_AUTHORIZE_URL = "https://login.dingtalk.com/oauth2/auth"
_TOKEN_URL = "https://api.dingtalk.com/v1.0/oauth2/userAccessToken"
_PROFILE_URL = "https://api.dingtalk.com/v1.0/contact/users/me"


class DingTalkAuthError(RuntimeError):
    """An authorization failure with a safe, frontend-facing reason code."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def is_configured() -> bool:
    return bool(
        settings.dingtalk_login_enabled
        and settings.dingtalk_login_client_id
        and settings.dingtalk_login_client_secret
        and settings.dingtalk_login_redirect_uri
    )


def build_authorize_url(state: str) -> str:
    if not is_configured():
        raise DingTalkAuthError("not_configured")
    params = {
        'redirect_uri': settings.dingtalk_login_redirect_uri,
        'response_type': 'code',
        'client_id': settings.dingtalk_login_client_id,
        'scope': 'openid',
        'state': state,
        'prompt': 'consent',
    }
    return f"{_AUTHORIZE_URL}?{urlencode(params)}"


def exchange_code(code: str) -> dict:
    """Exchange a short-lived DingTalk code without logging credentials or identity data."""
    if not is_configured():
        raise DingTalkAuthError("not_configured")
    if not code:
        raise DingTalkAuthError("invalid_code")

    try:
        token_data = _post_json(_TOKEN_URL, {
            "clientId": settings.dingtalk_login_client_id,
            "clientSecret": settings.dingtalk_login_client_secret,
            "code": code,
            "grantType": "authorization_code",
        }, stage="token_exchange")
        union_id = str(token_data.get("unionId") or "").strip()
        access_token = str(token_data.get("accessToken") or "").strip()
        profile = {}
        if access_token:
            profile = _get_json(_PROFILE_URL, {"x-acs-dingtalk-access-token": access_token}, stage="profile")
            union_id = union_id or str(profile.get("unionId") or "").strip()
        if not union_id:
            raise DingTalkAuthError("missing_identity")
        return {"union_id": union_id, "name": str(profile.get("nick") or "").strip()}
    except DingTalkAuthError:
        raise
    except (HTTPError, URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        logger.warning("DingTalk authorization exchange failed: error_type=%s", type(exc).__name__)
        raise DingTalkAuthError("authorize_failed") from exc


def _post_json(url: str, payload: dict, stage: str) -> dict:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    request = Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    return _read_json(request, stage)


def _get_json(url: str, headers: dict[str, str], stage: str) -> dict:
    return _read_json(Request(url, headers=headers, method="GET"), stage)


def _read_json(request: Request, stage: str) -> dict:
    try:
        with urlopen(request, timeout=settings.dingtalk_login_timeout_seconds) as response:
            if response.status >= 300:
                raise DingTalkAuthError("authorize_failed")
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        error_code = _read_error_code(exc)
        logger.warning(
            "DingTalk request failed: stage=%s status=%s error_code=%s",
            stage,
            exc.code,
            error_code or "unknown",
        )
        raise DingTalkAuthError(_http_error_reason(stage, error_code)) from exc
    if not isinstance(payload, dict):
        raise DingTalkAuthError("authorize_failed")
    return payload


def _read_error_code(error: HTTPError) -> str:
    try:
        payload = json.loads(error.read().decode("utf-8"))
    except (UnicodeDecodeError, ValueError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    value = payload.get("code") or payload.get("errcode") or payload.get("errorCode") or ""
    code = str(value).strip()
    return code[:100] if code.replace("_", "").replace("-", "").replace(".", "").isalnum() else ""


def _http_error_reason(stage: str, error_code: str) -> str:
    normalized = error_code.lower()
    if stage == "token_exchange":
        if "client" in normalized or "secret" in normalized:
            return "client_credentials_invalid"
        if "code" in normalized or "grant" in normalized:
            return "invalid_code"
        return "token_exchange_failed"
    return "profile_failed"
