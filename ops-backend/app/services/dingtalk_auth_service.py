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
    """An authorization failure that can be shown safely to an end user."""


def is_configured() -> bool:
    return bool(
        settings.dingtalk_login_enabled
        and settings.dingtalk_login_client_id
        and settings.dingtalk_login_client_secret
        and settings.dingtalk_login_redirect_uri
    )


def build_authorize_url(state: str) -> str:
    if not is_configured():
        raise DingTalkAuthError("钉钉登录尚未配置")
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
        raise DingTalkAuthError("钉钉登录尚未配置")
    if not code:
        raise DingTalkAuthError("钉钉授权信息无效")

    try:
        token_data = _post_json(_TOKEN_URL, {
            "clientId": settings.dingtalk_login_client_id,
            "clientSecret": settings.dingtalk_login_client_secret,
            "code": code,
            "grantType": "authorization_code",
        })
        union_id = str(token_data.get("unionId") or "").strip()
        access_token = str(token_data.get("accessToken") or "").strip()
        profile = {}
        if access_token:
            profile = _get_json(_PROFILE_URL, {"x-acs-dingtalk-access-token": access_token})
            union_id = union_id or str(profile.get("unionId") or "").strip()
        if not union_id:
            raise DingTalkAuthError("未获取到钉钉用户标识")
        return {"union_id": union_id, "name": str(profile.get("nick") or "").strip()}
    except DingTalkAuthError:
        raise
    except (HTTPError, URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        logger.warning("DingTalk authorization exchange failed: error_type=%s", type(exc).__name__)
        raise DingTalkAuthError("钉钉授权失败，请稍后重试") from exc


def _post_json(url: str, payload: dict) -> dict:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    request = Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    return _read_json(request)


def _get_json(url: str, headers: dict[str, str]) -> dict:
    return _read_json(Request(url, headers=headers, method="GET"))


def _read_json(request: Request) -> dict:
    with urlopen(request, timeout=settings.dingtalk_login_timeout_seconds) as response:
        if response.status >= 300:
            raise DingTalkAuthError("钉钉接口返回异常")
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise DingTalkAuthError("钉钉接口返回异常")
    return payload
