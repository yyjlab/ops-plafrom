import base64
import hashlib
import re

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.system_config import SystemConfig


EMAIL_KEYS = {
    "enabled": "email.enabled",
    "host": "email.host",
    "port": "email.port",
    "username": "email.username",
    "password": "email.password",
    "from_email": "email.from_email",
    "security_mode": "email.security_mode",
    "use_ssl": "email.use_ssl",
}
DINGTALK_KEYS = {
    "enabled": "dingtalk.enabled",
    "webhook": "dingtalk.webhook",
    "secret": "dingtalk.secret",
}
SLOW_QUERY_REPORT_KEYS = {
    "weekly_report_recipients": "slow_query.weekly_report_recipients",
    "weekly_report_day": "slow_query.weekly_report_day",
    "weekly_report_time": "slow_query.weekly_report_time",
}
SLOW_QUERY_REPORT_DAYS = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}


def _cipher() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode("utf-8")).digest())
    return Fernet(key)


def _values(db: Session) -> dict[str, SystemConfig]:
    return {item.config_key: item for item in db.query(SystemConfig).all()}


def _plain(values: dict[str, SystemConfig], key: str, default: str = "") -> str:
    item = values.get(key)
    return item.config_value if item else default


def get_system_config(db: Session) -> dict:
    values = _values(db)
    return {
        "email": {
            "enabled": _plain(values, EMAIL_KEYS["enabled"]) == "true",
            "host": _plain(values, EMAIL_KEYS["host"]),
            "port": int(_plain(values, EMAIL_KEYS["port"], "465")),
            "username": _plain(values, EMAIL_KEYS["username"]),
            "from_email": _plain(values, EMAIL_KEYS["from_email"]),
            "security_mode": _email_security_mode(values),
            "password_configured": bool(_plain(values, EMAIL_KEYS["password"])),
        },
        "dingtalk": {
            "enabled": _plain(values, DINGTALK_KEYS["enabled"]) == "true",
            "webhook_configured": bool(_plain(values, DINGTALK_KEYS["webhook"])),
            "secret_configured": bool(_plain(values, DINGTALK_KEYS["secret"])),
        },
    }


def get_notification_config(db: Session) -> dict:
    values = _values(db)
    return {
        "email": {
            "enabled": _plain(values, EMAIL_KEYS["enabled"]) == "true",
            "host": _plain(values, EMAIL_KEYS["host"]),
            "port": int(_plain(values, EMAIL_KEYS["port"], "465")),
            "username": _plain(values, EMAIL_KEYS["username"]),
            "password": _secret(values, EMAIL_KEYS["password"]),
            "from_email": _plain(values, EMAIL_KEYS["from_email"]),
            "security_mode": _email_security_mode(values),
        },
        "dingtalk": {
            "enabled": _plain(values, DINGTALK_KEYS["enabled"]) == "true",
            "webhook": _secret(values, DINGTALK_KEYS["webhook"]),
            "secret": _secret(values, DINGTALK_KEYS["secret"]),
        },
    }


def get_slow_query_weekly_report_recipients(db: Session) -> list[str]:
    values = _values(db)
    return [item.strip() for item in _plain(
        values, SLOW_QUERY_REPORT_KEYS["weekly_report_recipients"]
    ).split(",") if item.strip()]


def get_slow_query_weekly_report_config(db: Session) -> dict:
    values = _values(db)
    day = _plain(values, SLOW_QUERY_REPORT_KEYS["weekly_report_day"], "mon")
    report_time = _plain(values, SLOW_QUERY_REPORT_KEYS["weekly_report_time"], "10:00")
    return {
        "weekly_report_recipients": _plain(values, SLOW_QUERY_REPORT_KEYS["weekly_report_recipients"]),
        "weekly_report_day": day if day in SLOW_QUERY_REPORT_DAYS else "mon",
        "weekly_report_time": report_time if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", report_time) else "10:00",
    }


def save_slow_query_weekly_report_config(db: Session, data, user_id: int) -> dict:
    values = _values(db)
    _save(db, values, SLOW_QUERY_REPORT_KEYS["weekly_report_recipients"], data.weekly_report_recipients, user_id)
    _save(db, values, SLOW_QUERY_REPORT_KEYS["weekly_report_day"], data.weekly_report_day, user_id)
    _save(db, values, SLOW_QUERY_REPORT_KEYS["weekly_report_time"], data.weekly_report_time, user_id)
    db.commit()
    return get_slow_query_weekly_report_config(db)


def notification_channel_available(db: Session, recipients: list[str]) -> bool:
    config = get_notification_config(db)
    email = config["email"]
    email_ready = bool(recipients and email["enabled"] and email["host"] and email["from_email"] and (not email["username"] or email["password"]))
    dingtalk = config["dingtalk"]
    dingtalk_ready = bool(dingtalk["enabled"] and dingtalk["webhook"])
    return email_ready or dingtalk_ready


def _email_security_mode(values: dict[str, SystemConfig]) -> str:
    mode = _plain(values, EMAIL_KEYS["security_mode"])
    if mode in {"ssl", "starttls", "plain"}:
        return mode
    return "ssl" if _plain(values, EMAIL_KEYS["use_ssl"], "true") == "true" else "plain"


def _secret(values: dict[str, SystemConfig], key: str) -> str:
    value = _plain(values, key)
    if not value:
        return ""
    try:
        return _cipher().decrypt(value.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return ""


def _save(db: Session, values: dict[str, SystemConfig], key: str, value: str, user_id: int, secret: bool = False) -> None:
    item = values.get(key)
    stored_value = _cipher().encrypt(value.encode("utf-8")).decode("utf-8") if secret and value else value
    if item:
        item.config_value, item.is_secret, item.update_user = stored_value, 1 if secret else 0, user_id
    else:
        db.add(SystemConfig(config_key=key, config_value=stored_value, is_secret=1 if secret else 0, create_user=user_id, update_user=user_id))


def save_system_config(db: Session, data, user_id: int) -> dict:
    values = _values(db)
    for field in ("enabled", "host", "port", "username", "from_email", "security_mode"):
        _save(db, values, EMAIL_KEYS[field], str(getattr(data.email, field)).lower() if isinstance(getattr(data.email, field), bool) else str(getattr(data.email, field)), user_id)
    for field in ("enabled",):
        _save(db, values, DINGTALK_KEYS[field], str(getattr(data.dingtalk, field)).lower(), user_id)

    _save_secret(db, values, EMAIL_KEYS["password"], data.email.password, data.email.clear_password, user_id)
    _save_secret(db, values, DINGTALK_KEYS["webhook"], data.dingtalk.webhook, data.dingtalk.clear_webhook, user_id)
    _save_secret(db, values, DINGTALK_KEYS["secret"], data.dingtalk.secret, data.dingtalk.clear_secret, user_id)
    db.commit()
    return get_system_config(db)


def _save_secret(db: Session, values: dict[str, SystemConfig], key: str, value: str | None, clear: bool, user_id: int) -> None:
    if clear:
        _save(db, values, key, "", user_id, secret=True)
    elif value:
        _save(db, values, key, value, user_id, secret=True)
