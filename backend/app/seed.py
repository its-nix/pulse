"""Idempotent demo-user + assignee seeder. Run: python -m app.seed

Plan 6 Task 2 / P5 final-review mandate: seed a regional manager for all four
regions (originally only צפון + מרכז existed — שפלה ודרום + ירושלים added
here), a second technician user (so technician-linked Assignee coverage
spans more than one region), and an `Assignee` pool covering every
discipline × region combination (`SEED_ASSIGNEES` below).
"""

import asyncio
import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, new_totp_secret, totp_provisioning_uri
from app.models.fleet import Region
from app.models.user import Role, User
from app.models.workorder import Assignee, AssigneeKind, Discipline

DEMO_USERS: list[dict] = [
    {"username": "arik", "role": Role.NATIONAL_MANAGER, "region": None,
     "display_name": "אריק — מנהל אחזקה ארצי"},
    {"username": "dana.north", "role": Role.REGIONAL_MANAGER, "region": Region.NORTH.value,
     "display_name": "דנה — מנהלת אזור צפון"},
    {"username": "yossi.center", "role": Role.REGIONAL_MANAGER, "region": Region.CENTER.value,
     "display_name": "יוסי — מנהל אזור מרכז"},
    {"username": "avi.south", "role": Role.REGIONAL_MANAGER, "region": Region.SOUTH.value,
     "display_name": "אבי — מנהל אזור שפלה ודרום"},
    {"username": "noa.jerusalem", "role": Role.REGIONAL_MANAGER, "region": Region.JERUSALEM.value,
     "display_name": "נועה — מנהלת אזור ירושלים"},
    {"username": "rami.tech", "role": Role.TECHNICIAN, "region": Region.CENTER.value,
     "display_name": "רמי — טכנאי פנימי (מרכז)"},
    {"username": "moshe.tech", "role": Role.TECHNICIAN, "region": Region.NORTH.value,
     "display_name": "משה — טכנאי פנימי (צפון)"},
    {"username": "galit.exec", "role": Role.EXECUTIVE, "region": None,
     "display_name": "גלית — הנהלה"},
]

_ALL_DISCIPLINES = [d.value for d in Discipline]
_ALL_REGIONS = [r.value for r in Region]

# Two patterns, deliberately: the in-house technicians (rami.tech, moshe.tech)
# each get one Assignee row covering EVERY discipline in their OWN region
# (linked via user_id — Task 3 restricts a technician's PATCH to work orders
# assigned to *them*); the five national contractors each cover ONE
# discipline across ALL FOUR regions. Together every (region, discipline)
# pair in _ALL_REGIONS x _ALL_DISCIPLINES has at least one covering Assignee
# — see test_seed.py's coverage assertion.
SEED_ASSIGNEES: list[dict] = [
    {"name": "רמי — טכנאי פנימי (מרכז)", "kind": AssigneeKind.TECHNICIAN,
     "disciplines": _ALL_DISCIPLINES, "regions": [Region.CENTER.value],
     "linked_username": "rami.tech"},
    {"name": "משה — טכנאי פנימי (צפון)", "kind": AssigneeKind.TECHNICIAN,
     "disciplines": _ALL_DISCIPLINES, "regions": [Region.NORTH.value],
     "linked_username": "moshe.tech"},
    {"name": "קבלן מיזוג אוויר ארצי", "kind": AssigneeKind.CONTRACTOR,
     "disciplines": [Discipline.HVAC.value], "regions": _ALL_REGIONS,
     "linked_username": None},
    {"name": "קבלן חשמל ולוחות ארצי", "kind": AssigneeKind.CONTRACTOR,
     "disciplines": [Discipline.ELECTRICAL.value], "regions": _ALL_REGIONS,
     "linked_username": None},
    {"name": "קבלן UPS וגנרטורים ארצי", "kind": AssigneeKind.CONTRACTOR,
     "disciplines": [Discipline.UPS.value], "regions": _ALL_REGIONS,
     "linked_username": None},
    {"name": "קבלן אינסטלציה ארצי", "kind": AssigneeKind.CONTRACTOR,
     "disciplines": [Discipline.PLUMBING.value], "regions": _ALL_REGIONS,
     "linked_username": None},
    {"name": "קבלן תאורה ומבנה ארצי", "kind": AssigneeKind.CONTRACTOR,
     "disciplines": [Discipline.LIGHTING_BUILDING.value], "regions": _ALL_REGIONS,
     "linked_username": None},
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


async def seed_assignees(db: AsyncSession) -> int:
    """Insert missing rows from `SEED_ASSIGNEES` (matched by `name`, this
    module's deterministic key — `Assignee` has no unique constraint of its
    own, so idempotency is check-before-insert here, same pattern as `seed`
    and `app.engine.seed_thresholds.seed_defaults`). Requires `seed(db)` to
    have already run: `linked_username` entries are resolved against
    existing `User` rows. Returns the number of rows inserted.
    """
    existing_names = set(
        (await db.execute(select(Assignee.name))).scalars().all()
    )

    linked_usernames = [s["linked_username"] for s in SEED_ASSIGNEES if s["linked_username"]]
    users_by_username = {
        u.username: u
        for u in (
            await db.execute(select(User).where(User.username.in_(linked_usernames)))
        ).scalars()
    }

    inserted = 0
    for spec in SEED_ASSIGNEES:
        if spec["name"] in existing_names:
            continue
        user = users_by_username.get(spec["linked_username"]) if spec["linked_username"] else None
        db.add(
            Assignee(
                name=spec["name"],
                kind=spec["kind"],
                disciplines=list(spec["disciplines"]),
                regions=list(spec["regions"]),
                user_id=user.id if user is not None else None,
            )
        )
        inserted += 1

    await db.commit()
    return inserted


async def _main() -> None:
    from app.core.db import SessionLocal

    async with SessionLocal() as db:
        for username, uri in await seed(db):
            print(f"{username}: {uri}")
        inserted = await seed_assignees(db)
        print(f"Assignees inserted: {inserted}")


if __name__ == "__main__":
    asyncio.run(_main())
