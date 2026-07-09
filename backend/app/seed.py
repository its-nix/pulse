"""Idempotent demo-user seeder. Run: python -m app.seed"""

import asyncio
import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, new_totp_secret, totp_provisioning_uri
from app.models.user import Role, User

DEMO_USERS: list[dict] = [
    {"username": "arik", "role": Role.NATIONAL_MANAGER, "region": None,
     "display_name": "אריק — מנהל אחזקה ארצי"},
    {"username": "dana.north", "role": Role.REGIONAL_MANAGER, "region": "צפון",
     "display_name": "דנה — מנהלת אזור צפון"},
    {"username": "yossi.center", "role": Role.REGIONAL_MANAGER, "region": "מרכז",
     "display_name": "יוסי — מנהל אזור מרכז"},
    {"username": "rami.tech", "role": Role.TECHNICIAN, "region": "מרכז",
     "display_name": "רמי — טכנאי מיזוג"},
    {"username": "galit.exec", "role": Role.EXECUTIVE, "region": None,
     "display_name": "גלית — הנהלה"},
]


async def seed(db: AsyncSession) -> list[tuple[str, str]]:
    password = os.environ.get("SEED_PASSWORD", "Demo!2026")
    for spec in DEMO_USERS:
        exists = (
            await db.execute(select(User).where(User.username == spec["username"]))
        ).scalar_one_or_none()
        if exists is not None:
            continue
        secret = new_totp_secret()
        db.add(User(password_hash=hash_password(password), totp_secret=secret, **spec))
    await db.commit()
    demo_usernames = [spec["username"] for spec in DEMO_USERS]
    users = (
        await db.execute(select(User).where(User.username.in_(demo_usernames)))
    ).scalars()
    return [(u.username, totp_provisioning_uri(u.totp_secret, u.username)) for u in users]


async def _main() -> None:
    from app.core.db import SessionLocal

    async with SessionLocal() as db:
        for username, uri in await seed(db):
            print(f"{username}: {uri}")


if __name__ == "__main__":
    asyncio.run(_main())
