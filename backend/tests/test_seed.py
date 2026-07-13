import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.engine.seed_thresholds import DEFAULT_THRESHOLDS, seed_if_empty
from app.models.approved_email import ApprovedEmail
from app.models.fleet import Region
from app.models.threshold import ThresholdConfig
from app.models.user import Role, User
from app.models.workorder import Assignee, AssigneeKind, Discipline
from app.seed import SEED_ASSIGNEES, seed, seed_approved_emails, seed_assignees

DEMO_USER_COUNT = 8  # arik, dana.north, yossi.center, avi.south, noa.jerusalem,
# rami.tech, moshe.tech, galit.exec


@pytest.mark.asyncio
async def test_seed_creates_all_roles(db):
    pairs = await seed(db)
    assert len(pairs) == DEMO_USER_COUNT
    assert all(uri.startswith("otpauth://totp/") for _, uri in pairs)

    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == DEMO_USER_COUNT
    roles = {u.role for u in (await db.execute(select(User))).scalars()}
    assert roles == {Role.NATIONAL_MANAGER, Role.REGIONAL_MANAGER,
                     Role.TECHNICIAN, Role.EXECUTIVE}


@pytest.mark.asyncio
async def test_seed_is_idempotent(db):
    await seed(db)
    await seed(db)
    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == DEMO_USER_COUNT


@pytest.mark.asyncio
async def test_seed_partial_state_returns_all_users(db):
    pairs = await seed(db)
    assert len(pairs) == DEMO_USER_COUNT
    # delete two users, reseed — must recreate them and still return all of them
    from sqlalchemy import delete
    await db.execute(delete(User).where(User.username.in_(["arik", "rami.tech"])))
    await db.commit()
    pairs = await seed(db)
    assert len(pairs) == DEMO_USER_COUNT
    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == DEMO_USER_COUNT


# --- Plan 6 Task 2: four-region regional-manager + assignee coverage ----------


@pytest.mark.asyncio
async def test_seed_covers_all_four_regions_with_regional_managers(db):
    await seed(db)
    stmt = select(User.region).where(User.role == Role.REGIONAL_MANAGER)
    regions = set((await db.execute(stmt)).scalars().all())
    assert regions == {r.value for r in Region}


@pytest.mark.asyncio
async def test_seed_creates_two_technicians_in_different_regions(db):
    await seed(db)
    stmt = select(User).where(User.role == Role.TECHNICIAN)
    technicians = (await db.execute(stmt)).scalars().all()
    assert len(technicians) == 2
    regions = {t.region for t in technicians}
    assert len(regions) == 2  # each technician in their own region


@pytest.mark.asyncio
async def test_seed_assignees_idempotent(db):
    await seed(db)
    first = await seed_assignees(db)
    assert first == len(SEED_ASSIGNEES)
    second = await seed_assignees(db)
    assert second == 0
    count = (await db.execute(select(func.count()).select_from(Assignee))).scalar_one()
    assert count == len(SEED_ASSIGNEES)


@pytest.mark.asyncio
async def test_seed_assignees_cover_every_discipline_region_pair(db):
    await seed(db)
    await seed_assignees(db)
    assignees = (await db.execute(select(Assignee))).scalars().all()

    for region in Region:
        for discipline in Discipline:
            covered = any(
                region.value in a.regions and discipline.value in a.disciplines
                for a in assignees
            )
            assert covered, f"no assignee covers {region.value} x {discipline.value}"


@pytest.mark.asyncio
async def test_seed_assignees_link_technician_users(db):
    await seed(db)
    await seed_assignees(db)

    rami = (
        await db.execute(select(User).where(User.username == "rami.tech"))
    ).scalar_one()
    moshe = (
        await db.execute(select(User).where(User.username == "moshe.tech"))
    ).scalar_one()

    rami_assignee = (
        await db.execute(select(Assignee).where(Assignee.user_id == rami.id))
    ).scalar_one()
    assert rami_assignee.kind.value == "technician"
    assert Region.CENTER.value in rami_assignee.regions
    assert set(rami_assignee.disciplines) == {d.value for d in Discipline}

    moshe_assignee = (
        await db.execute(select(Assignee).where(Assignee.user_id == moshe.id))
    ).scalar_one()
    assert moshe_assignee.kind.value == "technician"
    assert Region.NORTH.value in moshe_assignee.regions
    assert set(moshe_assignee.disciplines) == {d.value for d in Discipline}


@pytest.mark.asyncio
async def test_seed_technician_display_name_matches_linked_assignee_name(db):
    """Plan 7 final-review Concern #3 ("technician display-label mismatch"): `moshe.tech`'s
    header display used to read "משה — טכנאי חשמל" (electrician) while his linked `Assignee`
    row (and every work-plan card built from it) correctly showed "משה — טכנאי פנימי (צפון)"
    — cosmetic, but a real user-facing inconsistency for the same person. `rami.tech` carried
    the identical pattern ("רמי — טכנאי מיזוג" vs. "רמי — טכנאי פנימי (מרכז)"), just never
    exercised live in the smoke that first surfaced this. Every technician `User.display_name`
    must now match their linked `Assignee.name` verbatim, for both seeded technicians.
    """
    await seed(db)
    await seed_assignees(db)

    technicians = (
        await db.execute(select(User).where(User.role == Role.TECHNICIAN))
    ).scalars().all()
    assert len(technicians) == 2  # sanity: this test must actually cover both

    for tech in technicians:
        assignee = (
            await db.execute(select(Assignee).where(Assignee.user_id == tech.id))
        ).scalar_one()
        assert tech.display_name == assignee.name


@pytest.mark.asyncio
async def test_seed_assignees_requires_no_dangling_user_ids(db):
    # contractor rows carry no linked_username -> user_id stays None
    await seed(db)
    await seed_assignees(db)
    contractors = (
        await db.execute(select(Assignee).where(Assignee.kind == AssigneeKind.CONTRACTOR))
    ).scalars().all()
    assert len(contractors) == 5
    assert all(c.user_id is None for c in contractors)


# --- F3: startup threshold-seed safety net (Plan 5 final review) --------------


@pytest.mark.asyncio
async def test_seed_if_empty_seeds_defaults_when_table_empty(db):
    count = (await db.execute(select(func.count()).select_from(ThresholdConfig))).scalar_one()
    assert count == 0

    inserted = await seed_if_empty(db)
    assert inserted == len(DEFAULT_THRESHOLDS) == 13

    count = (await db.execute(select(func.count()).select_from(ThresholdConfig))).scalar_one()
    assert count == 13


# --- Plan 11 Task 1: OAUTH_SEED_EMAILS allowlist seed hook --------------------


@pytest.mark.asyncio
async def test_seed_approved_emails_noop_when_config_empty(db, monkeypatch):
    monkeypatch.setattr(settings, "oauth_seed_emails", "")
    inserted = await seed_approved_emails(db)
    assert inserted == 0
    count = (await db.execute(select(func.count()).select_from(ApprovedEmail))).scalar_one()
    assert count == 0


@pytest.mark.asyncio
async def test_seed_approved_emails_parses_role_and_region(db, monkeypatch):
    monkeypatch.setattr(
        settings, "oauth_seed_emails",
        "arik@example.com:national_manager,"
        f"dana@example.com:regional_manager:{Region.NORTH.value}",
    )
    inserted = await seed_approved_emails(db)
    assert inserted == 2

    rows = {r.email: r for r in (await db.execute(select(ApprovedEmail))).scalars().all()}
    assert rows["arik@example.com"].role == Role.NATIONAL_MANAGER
    assert rows["arik@example.com"].region is None
    assert rows["arik@example.com"].added_by is None
    assert rows["dana@example.com"].role == Role.REGIONAL_MANAGER
    assert rows["dana@example.com"].region == Region.NORTH.value


@pytest.mark.asyncio
async def test_seed_approved_emails_lowercases_email(db, monkeypatch):
    monkeypatch.setattr(settings, "oauth_seed_emails", "Arik@Example.com:executive")
    await seed_approved_emails(db)
    row = (await db.execute(select(ApprovedEmail))).scalar_one()
    assert row.email == "arik@example.com"


@pytest.mark.asyncio
async def test_seed_approved_emails_is_idempotent(db, monkeypatch):
    monkeypatch.setattr(settings, "oauth_seed_emails", "arik@example.com:national_manager")
    first = await seed_approved_emails(db)
    assert first == 1
    second = await seed_approved_emails(db)
    assert second == 0
    count = (await db.execute(select(func.count()).select_from(ApprovedEmail))).scalar_one()
    assert count == 1


@pytest.mark.asyncio
async def test_seed_approved_emails_rejects_regional_role_without_region(db, monkeypatch):
    monkeypatch.setattr(settings, "oauth_seed_emails", "dana@example.com:regional_manager")
    with pytest.raises(ValueError, match="requires a region"):
        await seed_approved_emails(db)


@pytest.mark.asyncio
async def test_seed_approved_emails_rejects_national_role_with_region(db, monkeypatch):
    monkeypatch.setattr(
        settings, "oauth_seed_emails",
        f"arik@example.com:national_manager:{Region.NORTH.value}",
    )
    with pytest.raises(ValueError, match="must not carry a region"):
        await seed_approved_emails(db)


@pytest.mark.asyncio
async def test_seed_approved_emails_rejects_unknown_role(db, monkeypatch):
    monkeypatch.setattr(settings, "oauth_seed_emails", "arik@example.com:superadmin")
    with pytest.raises(ValueError, match="unknown role"):
        await seed_approved_emails(db)


@pytest.mark.asyncio
async def test_seed_if_empty_is_noop_when_any_row_exists(db):
    # a manager has already tuned the default vibration_rms threshold
    db.add(
        ThresholdConfig(
            parameter="vibration_rms", equipment_id=None,
            warning=5.5, critical=9.0, updated_by="lior",
        )
    )
    await db.commit()

    inserted = await seed_if_empty(db)
    assert inserted == 0

    count = (await db.execute(select(func.count()).select_from(ThresholdConfig))).scalar_one()
    assert count == 1
    stmt = select(ThresholdConfig).where(ThresholdConfig.parameter == "vibration_rms")
    row = (await db.execute(stmt)).scalar_one()
    assert row.warning == 5.5
    assert row.critical == 9.0
    assert row.updated_by == "lior"
