import asyncio

import httpx
from prisma.models import User

from app.db.client import prisma


async def get_user_by_id(*, user_id: str) -> User | None:
    for attempt in range(3):
        try:
            return await prisma.user.find_unique(where={"id": user_id})
        except httpx.ReadTimeout:
            if attempt == 2:
                raise
            await asyncio.sleep(0.5 * (attempt + 1))
    return None  # unreachable


async def get_user_by_email(*, email: str) -> User | None:
    return await prisma.user.find_unique(where={"email": email})

