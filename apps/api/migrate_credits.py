"""
One-time migration: add plan/credits/creditsResetAt to existing users that lack them.
Run from apps/api/: python3 migrate_credits.py
"""
import asyncio
from datetime import datetime, timezone

from prisma import Prisma


async def main() -> None:
    db = Prisma()
    await db.connect()
    try:
        users = await db.user.find_many()
        now = datetime.now(timezone.utc)
        updated = 0
        for user in users:
            fields: dict = {}
            if getattr(user, "plan", None) is None:
                fields["plan"] = "free"
            if getattr(user, "credits", None) is None:
                fields["credits"] = 100
            if getattr(user, "creditsResetAt", None) is None:
                fields["creditsResetAt"] = now
            if fields:
                await db.user.update(where={"id": user.id}, data=fields)
                updated += 1
        print(f"Migrated {updated} / {len(users)} users.")
    finally:
        await db.disconnect()


asyncio.run(main())
