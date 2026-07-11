"""Demo CLI smoke tests (Plan 7 Task 4): list / trigger / abort / reset via
`app.demo.cli.main()`, invoked directly with argv + an injected session
factory pointed at the test DB (mirrors the pattern every other module's
`__main__` uses, but testable without a real `SessionLocal`/container swap).
"""

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.demo import service
from app.demo.cli import main
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, Region
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.user import Role, User

NOW = datetime(2026, 7, 10, 12, 0, tzinfo=UTC)


def session_factory_for(db):
    @asynccontextmanager
    async def factory():
        yield db

    return factory


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(
    db, branch: Branch, system: BuildingSystem = BuildingSystem.HVAC
) -> Equipment:
    eq = Equipment(
        branch_id=branch.id, system=system, kind="compressor", label="מדחס 1", baseline={}
    )
    db.add(eq)
    await db.flush()
    return eq


async def make_national_manager(db, username: str = "cli-manager") -> User:
    user = User(
        username=username, password_hash="x", totp_secret="s",
        role=Role.NATIONAL_MANAGER, display_name="מנהל",
    )
    db.add(user)
    await db.flush()
    return user


@pytest.mark.asyncio
async def test_cli_list_empty(db, capsys):
    await db.commit()
    code = await main(["list"], session_factory=session_factory_for(db))
    assert code == 0
    assert "No active" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_cli_trigger_list_and_abort(db, capsys):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    await make_national_manager(db)
    await db.commit()

    code = await main(
        [
            "trigger", "--storyline", "bearing_wear", "--branch-id", str(branch.id),
            "--equipment-id", str(equipment.id), "--warp", "500",
        ],
        session_factory=session_factory_for(db),
    )
    assert code == 0
    assert "Triggered run" in capsys.readouterr().out

    run = (await db.execute(select(ScenarioRun))).scalars().first()
    assert run is not None
    assert run.status == ScenarioStatus.ACTIVE
    assert run.warp_factor == 500.0

    code = await main(["list"], session_factory=session_factory_for(db))
    assert code == 0
    assert "bearing_wear" in capsys.readouterr().out

    code = await main(["abort", str(run.id)], session_factory=session_factory_for(db))
    assert code == 0
    await db.refresh(run)
    assert run.status == ScenarioStatus.RECOVERING


@pytest.mark.asyncio
async def test_cli_trigger_unknown_storyline_exits_nonzero(db, capsys):
    branch = await make_branch(db)
    await make_national_manager(db)
    await db.commit()

    code = await main(
        ["trigger", "--storyline", "not_a_storyline", "--branch-id", str(branch.id)],
        session_factory=session_factory_for(db),
    )
    assert code != 0
    assert capsys.readouterr().err


@pytest.mark.asyncio
async def test_cli_trigger_without_national_manager_user_exits_nonzero(db, capsys):
    branch = await make_branch(db)
    await db.commit()

    code = await main(
        ["trigger", "--storyline", "bearing_wear", "--branch-id", str(branch.id)],
        session_factory=session_factory_for(db),
    )
    assert code != 0


@pytest.mark.asyncio
async def test_cli_abort_unknown_run_exits_nonzero(db, capsys):
    code = await main(["abort", "999999"], session_factory=session_factory_for(db))
    assert code != 0
    assert capsys.readouterr().err


@pytest.mark.asyncio
async def test_cli_reset_smoke(db, capsys):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    await make_national_manager(db)
    await db.commit()

    await main(
        [
            "trigger", "--storyline", "bearing_wear", "--branch-id", str(branch.id),
            "--equipment-id", str(equipment.id),
        ],
        session_factory=session_factory_for(db),
    )
    capsys.readouterr()

    code = await main(["reset"], session_factory=session_factory_for(db))
    assert code == 0
    assert "Reset complete" in capsys.readouterr().out

    assert await service.active_runs(db) == []


@pytest.mark.asyncio
async def test_cli_reset_with_explicit_since(db, capsys):
    # Within the 7-day floor (see `test_cli_reset_clamps_since_older_than_floor`
    # below for the clamp itself), so this proves plain --since is honored
    # verbatim, not that the floor was hit.
    recent_since = (datetime.now(UTC) - timedelta(days=1)).replace(microsecond=0)
    await db.commit()
    code = await main(
        ["reset", "--since", recent_since.isoformat()],
        session_factory=session_factory_for(db),
    )
    assert code == 0
    out = capsys.readouterr().out
    assert recent_since.isoformat() in out
    assert "since_clamped: False" in out


@pytest.mark.asyncio
async def test_cli_reset_clamps_since_older_than_floor(db, capsys):
    """Task 4 review Critical 1: the CLI shares `perform_reset`'s floor, so a
    stale/typo'd `--since` (e.g. an old demo's timestamp) can't reach further
    back than 7 days even though the CLI itself validates nothing."""
    old_since = (datetime.now(UTC) - timedelta(days=365)).replace(microsecond=0)
    await db.commit()
    code = await main(
        ["reset", "--since", old_since.isoformat()],
        session_factory=session_factory_for(db),
    )
    assert code == 0
    out = capsys.readouterr().out
    assert old_since.isoformat() not in out
    assert "since_clamped: True" in out


@pytest.mark.asyncio
async def test_cli_reset_rejects_future_since(db, capsys):
    """Task 4 re-review HIGH: unlike the API route (which used to be the
    only place rejecting a future `since`), the CLI called `perform_reset`
    directly with no upper-bound guard at all -- a near-future value used to
    return exit 0 / "Reset complete" with every deletion count at 0 (silent
    false-success), and a far-future value crashed with a raw Postgres error
    instead of a controlled message. Both now go through `perform_reset`'s
    shared validation and exit 1 with a clean `error: ...` message."""
    future_since = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    await db.commit()
    code = await main(
        ["reset", "--since", future_since],
        session_factory=session_factory_for(db),
    )
    assert code == 1
    err = capsys.readouterr().err
    assert "error:" in err
    assert "future" in err


@pytest.mark.asyncio
async def test_cli_reset_rejects_naive_since(db, capsys):
    """Task 4 re-review LOW2: a naive (no-tzinfo) `--since` used to reach the
    `since_floor` comparison inside `perform_reset` and raise an unhandled
    `TypeError`, producing a raw Python traceback instead of the CLI's own
    controlled `error: ...` message + exit 1."""
    await db.commit()
    code = await main(
        ["reset", "--since", "2026-07-10T10:00:00"],
        session_factory=session_factory_for(db),
    )
    assert code == 1
    err = capsys.readouterr().err
    assert "error:" in err
    assert "timezone" in err


@pytest.mark.asyncio
async def test_cli_reset_future_since_runs_no_phase_at_all(db, capsys):
    """Task 4 re-review HIGH, the exact reproduced silent-false-success
    scenario via the CLI path: a near-future `--since` must be rejected
    BEFORE phase (1) terminates the active run."""
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    await make_national_manager(db)
    await db.commit()

    code = await main(
        [
            "trigger", "--storyline", "bearing_wear", "--branch-id", str(branch.id),
            "--equipment-id", str(equipment.id),
        ],
        session_factory=session_factory_for(db),
    )
    assert code == 0
    capsys.readouterr()

    run = (await db.execute(select(ScenarioRun))).scalars().one()
    assert run.status == ScenarioStatus.ACTIVE

    near_future_since = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    code = await main(
        ["reset", "--since", near_future_since],
        session_factory=session_factory_for(db),
    )
    assert code == 1

    await db.refresh(run)
    assert run.status == ScenarioStatus.ACTIVE
