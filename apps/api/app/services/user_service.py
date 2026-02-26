from prisma.models import User

from app.db.client import prisma


async def get_user_by_id(*, user_id: str) -> User | None:
    return await prisma.user.find_unique(where={"id": user_id})


async def get_user_by_email(*, email: str) -> User | None:
    return await prisma.user.find_unique(where={"email": email})

