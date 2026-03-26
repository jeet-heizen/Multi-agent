from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

from prisma.models import User

from app.core.security import create_access_token, hash_password, verify_password
from app.core.settings import settings
from app.db.client import prisma
from app.utils.crypto import sha256_hex


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: str


async def _generate_unique_username(email: str) -> str:
    """Derive a unique username from the email prefix."""
    import random
    import re
    import string

    base = email.split("@")[0]
    base = re.sub(r"[^a-zA-Z0-9-]", "", base).lower()
    if not base:
        base = "user"

    candidate = base
    existing = await prisma.user.find_first(where={"username": candidate})
    if not existing:
        return candidate

    for _ in range(10):
        suffix = "".join(random.choices(string.digits, k=4))
        candidate = f"{base}-{suffix}"
        existing = await prisma.user.find_first(where={"username": candidate})
        if not existing:
            return candidate

    return f"{base}-{''.join(random.choices(string.ascii_lowercase + string.digits, k=6))}"


async def register_user(*, email: str, password: str) -> User:
    existing = await prisma.user.find_unique(where={"email": email})
    if existing is not None:
        raise AuthError("Email already registered")

    try:
        password_hash = hash_password(password)
    except ValueError as exc:
        raise AuthError(str(exc)) from exc

    username = await _generate_unique_username(email)
    user = await prisma.user.create(data={"email": email, "passwordHash": password_hash, "username": username})
    return user


async def login_user(*, email: str, password: str) -> TokenPair:
    user = await prisma.user.find_unique(where={"email": email})
    if user is None:
        raise AuthError("Invalid credentials")

    try:
        ok = verify_password(password=password, password_hash=user.passwordHash)
    except ValueError as exc:
        raise AuthError(str(exc)) from exc

    if not ok:
        raise AuthError("Invalid credentials")

    token_pair = await _issue_token_pair(user_id=user.id)
    return token_pair


async def refresh_tokens(*, refresh_token: str) -> TokenPair:
    token_hash = sha256_hex(refresh_token)
    token_row = await prisma.refreshtoken.find_first(
        where={"tokenHash": token_hash, "revokedAt": None},
        order={"createdAt": "desc"},
    )
    if token_row is None:
        raise AuthError("Invalid refresh token")

    if token_row.expiresAt <= datetime.now(UTC):
        raise AuthError("Refresh token expired")

    await prisma.refreshtoken.update(
        where={"id": token_row.id},
        data={"revokedAt": datetime.now(UTC)},
    )

    return await _issue_token_pair(user_id=token_row.userId)


async def logout_refresh_token(*, refresh_token: str) -> None:
    token_hash = sha256_hex(refresh_token)
    token_row = await prisma.refreshtoken.find_first(where={"tokenHash": token_hash, "revokedAt": None})
    if token_row is None:
        return
    await prisma.refreshtoken.update(where={"id": token_row.id}, data={"revokedAt": datetime.now(UTC)})


async def _issue_token_pair(*, user_id: str) -> TokenPair:
    access_token = create_access_token(user_id=user_id)

    refresh_token = token_urlsafe(48)
    refresh_expires_at = datetime.now(UTC) + timedelta(seconds=settings.REFRESH_TOKEN_TTL_SECONDS)
    await prisma.refreshtoken.create(
        data={
            "userId": user_id,
            "tokenHash": sha256_hex(refresh_token),
            "expiresAt": refresh_expires_at,
        }
    )

    return TokenPair(access_token=access_token, refresh_token=refresh_token)

