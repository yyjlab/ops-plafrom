import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt

from app.core.config import settings


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def verify_password(plain: str, hashed: str) -> bool:
    return hash_password(plain) == hashed


def create_access_token(subject: Any) -> str:
    expire = datetime.now(timezone.utc) + timedelta(seconds=settings.token_expire_seconds)
    payload = {"sub": str(subject), "exp": expire}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> str | None:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
        return payload.get("sub")
    except JWTError:
        return None


def create_temporary_token(payload: dict, expires_in_seconds: int) -> str:
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in_seconds)
    return jwt.encode({**payload, "exp": expires_at}, settings.secret_key, algorithm="HS256")


def decode_temporary_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except JWTError:
        return None
