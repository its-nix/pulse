"""Idempotent demo-user + assignee seeder. Run: python -m app.seed

Plan 6 Task 2 / P5 final-review mandate: seed a regional manager for all four
regions (originally only צפון + מרכז existed — שפלה ודרום + ירושלים added
here), a second technician user (so technician-linked Assignee coverage
spans more than one region), and an `Assignee` pool covering every
discipline × region combination (`SEED_ASSIGNEES` below).
"""

import asyncio
import os
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password, new_totp_secret, totp_provisioning_uri
from app.models.approved_email import ApprovedEmail, normalize_email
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
    # Demo users are always `auth_provider='local'` with a freshly-generated
    # secret (`new_totp_secret()` above) — `totp_secret` is `str | None` at
    # the type level only because of Plan 11's Google-OAuth nullable columns.
    return [
        (u.username, totp_provisioning_uri(cast(str, u.totp_secret), u.username)) for u in users
    ]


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


_REGION_BY_VALUE = {r.value: r for r in Region}
_REGIONAL_ROLES = {Role.REGIONAL_MANAGER, Role.TECHNICIAN}


def _parse_oauth_seed_emails(csv: str) -> list[dict]:
    """Parse `OAUTH_SEED_EMAILS` (`email:role[:region]`, comma-separated)
    into `ApprovedEmail`-ready specs. Raises `ValueError` on a malformed
    entry (unknown role/region, or a region mismatch — required for
    `REGIONAL_MANAGER`/`TECHNICIAN`, forbidden for
    `NATIONAL_MANAGER`/`EXECUTIVE`, same rule Task 4's admin API validates)
    — fail loud at startup rather than silently skip a typo'd config entry.
    """
    specs: list[dict] = []
    for raw in csv.split(","):
        entry = raw.strip()
        if not entry:
            continue
        parts = entry.split(":")
        if len(parts) not in (2, 3):
            raise ValueError(f"OAUTH_SEED_EMAILS: malformed entry {entry!r}")
        email, role_str = parts[0], parts[1]
        region_str: str | None = parts[2] if len(parts) == 3 else None
        try:
            role = Role(role_str)
        except ValueError as exc:
            raise ValueError(f"OAUTH_SEED_EMAILS: unknown role {role_str!r} in {entry!r}") from exc
        region: str | None = None
        if region_str:
            if region_str not in _REGION_BY_VALUE:
                raise ValueError(
                    f"OAUTH_SEED_EMAILS: unknown region {region_str!r} in {entry!r}"
                )
            region = region_str
        if role in _REGIONAL_ROLES and region is None:
            raise ValueError(f"OAUTH_SEED_EMAILS: {role.value} requires a region in {entry!r}")
        if role not in _REGIONAL_ROLES and region is not None:
            raise ValueError(
                f"OAUTH_SEED_EMAILS: {role.value} must not carry a region in {entry!r}"
            )
        specs.append({"email": normalize_email(email), "role": role, "region": region})
    return specs


async def seed_approved_emails(db: AsyncSession) -> int:
    """Idempotent (check-before-insert by normalized email, same pattern as
    `seed`/`seed_assignees`) provisioning of `OAUTH_SEED_EMAILS`-configured
    allowlist entries. `added_by` is left `None` — no acting admin at
    startup (see `app.models.approved_email.ApprovedEmail` docstring).
    Returns the number of rows inserted; no-ops (returns 0) when
    `settings.oauth_seed_emails` is empty (the default — never required for
    the demo to boot).
    """
    if not settings.oauth_seed_emails.strip():
        return 0

    specs = _parse_oauth_seed_emails(settings.oauth_seed_emails)
    if not specs:
        return 0

    existing_emails = set(
        (await db.execute(select(ApprovedEmail.email))).scalars().all()
    )

    inserted = 0
    for spec in specs:
        if spec["email"] in existing_emails:
            continue
        db.add(ApprovedEmail(
            email=spec["email"], role=spec["role"], region=spec["region"], added_by=None,
        ))
        existing_emails.add(spec["email"])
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
        allowlist_inserted = await seed_approved_emails(db)
        print(f"Approved emails inserted: {allowlist_inserted}")


if __name__ == "__main__":
    asyncio.run(_main())
