from __future__ import annotations

from datetime import UTC, datetime

from prisma.models import Secret

from app.core.settings import settings
from app.db.client import prisma
from app.utils.crypto import decrypt_str, derive_aes256_key, encrypt_str


class SecretError(Exception):
    pass


async def upsert_secret(*, user_id: str, key: str, value: str) -> None:
    aes_key = derive_aes256_key(settings.APP_SECRET_KEY)
    encrypted_value = encrypt_str(key=aes_key, plaintext=value)

    existing = await prisma.secret.find_first(where={"userId": user_id, "key": key})
    if existing is None:
        await prisma.secret.create(data={"userId": user_id, "key": key, "encryptedValue": encrypted_value})
        return

    await prisma.secret.update(
        where={"id": existing.id},
        data={"encryptedValue": encrypted_value, "updatedAt": datetime.now(UTC)},
    )


async def delete_secret(*, user_id: str, key: str) -> None:
    existing = await prisma.secret.find_first(where={"userId": user_id, "key": key})
    if existing is None:
        return
    await prisma.secret.delete(where={"id": existing.id})


async def list_secrets(*, user_id: str) -> list[Secret]:
    secrets = await prisma.secret.find_many(where={"userId": user_id}, order={"updatedAt": "desc"})
    return secrets


async def has_secret(*, user_id: str, key: str) -> bool:
    existing = await prisma.secret.find_first(where={"userId": user_id, "key": key})
    return existing is not None


async def get_secret(*, user_id: str, key: str) -> str | None:
    """Return decrypted secret value for server-side use (e.g. SMTP). Returns None if not found."""
    existing = await prisma.secret.find_first(where={"userId": user_id, "key": key})
    if existing is None:
        return None
    aes_key = derive_aes256_key(settings.APP_SECRET_KEY)
    return decrypt_str(key=aes_key, packed_b64=existing.encryptedValue)

