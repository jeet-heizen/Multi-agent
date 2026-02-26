from __future__ import annotations

from datetime import UTC, datetime, timedelta

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.settings import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

_BCRYPT_MAX_PASSWORD_BYTES = 72


def _validate_bcrypt_password(password: str) -> None:
    if len(password.encode("utf-8")) > _BCRYPT_MAX_PASSWORD_BYTES:
        raise ValueError("Password too long (max 72 bytes)")


def hash_password(password: str) -> str:
    _validate_bcrypt_password(password)
    return pwd_context.hash(password)


def verify_password(*, password: str, password_hash: str) -> bool:
    _validate_bcrypt_password(password)
    return pwd_context.verify(password, password_hash)


def create_access_token(*, user_id: str) -> str:
    expires_at = datetime.now(UTC) + timedelta(seconds=settings.ACCESS_TOKEN_TTL_SECONDS)
    payload = {"sub": user_id, "type": "access", "exp": int(expires_at.timestamp())}
    return jwt.encode(payload, settings.APP_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


class AccessTokenError(Exception):
    pass


def verify_access_token(token: str) -> str:
    try:
        payload = jwt.decode(
            token,
            settings.APP_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require_sub": True},
        )
    except JWTError as exc:
        raise AccessTokenError("Invalid token") from exc

    token_type = payload.get("type")
    if token_type != "access":
        raise AccessTokenError("Invalid token type")

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise AccessTokenError("Invalid token subject")

    return sub

