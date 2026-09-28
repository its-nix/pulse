"""Ingest token/point CLI (ingestion spec §4.4, §5, §6): `issue`/`revoke`/
`list` gateway tokens and `map-point`, via `app.ingest.cli.main()` with an
injected session factory (same pattern as `tests/test_demo_cli.py`).
"""

from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.security import hash_token
from app.ingest import cli
from app.ingest.cli import main
from app.models.audit import AuditLog
from app.models.fleet import Branch, BranchSize, Equipment, MonitoringPoint, Region
from app.models.ingest import IngestToken


def session_factory_for(db):
    @asynccontextmanager
    async def factory():
        yield db

    return factory


async def make_branch(db) -> Branch:
    branch = Branch(name=f"b-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.commit()
    return branch


async def run(db, *argv: str) -> int:
    return await main(list(argv), session_factory=session_factory_for(db))


@pytest.mark.asyncio
async def test_issue_prints_token_once_and_stores_only_its_hash(db, capsys):
    branch = await make_branch(db)
    code = await run(
        db, "issue", "--branch", str(branch.id), "--name", "gw-1", "--source", "replay"
    )
    assert code == 0
    token = capsys.readouterr().out.strip().splitlines()[-1]
    assert token.startswith("pulse_ingest_")

    row = (await db.execute(select(IngestToken))).scalar_one()
    assert row.branch_id == branch.id
    assert row.source == "replay"
    assert row.token_hash == hash_token(token)
    assert token not in row.token_hash

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "ingest_token_issued"))
    ).scalar_one()
    assert audit.details == {"branch_id": branch.id, "name": "gw-1", "source": "replay"}
    assert token not in str(audit.details)


@pytest.mark.asyncio
async def test_device_token_cannot_be_issued_on_a_replay_only_instance(db, capsys, monkeypatch):
    monkeypatch.setattr(cli.settings, "ingest_allowed_sources", "replay")
    branch = await make_branch(db)
    code = await run(db, "issue", "--branch", str(branch.id), "--name", "gw", "--source", "device")
    assert code == 1
    assert "not allowed" in capsys.readouterr().err
    assert (await db.execute(select(IngestToken))).scalars().all() == []


@pytest.mark.asyncio
async def test_device_token_can_be_issued_where_allowed(db, monkeypatch):
    monkeypatch.setattr(cli.settings, "ingest_allowed_sources", "replay,device")
    branch = await make_branch(db)
    code = await run(db, "issue", "--branch", str(branch.id), "--name", "gw", "--source", "device")
    assert code == 0


@pytest.mark.asyncio
async def test_issue_rejects_unknown_branch(db, capsys):
    code = await run(db, "issue", "--branch", "999999", "--name", "gw", "--source", "replay")
    assert code == 1
    assert (await db.execute(select(IngestToken))).scalars().all() == []


@pytest.mark.asyncio
async def test_revoke_sets_revoked_at_and_audits(db, capsys):
    branch = await make_branch(db)
    await run(db, "issue", "--branch", str(branch.id), "--name", "gw", "--source", "replay")
    row = (await db.execute(select(IngestToken))).scalar_one()

    assert await run(db, "revoke", "--id", str(row.id)) == 0
    await db.refresh(row)
    assert row.revoked_at is not None
    actions = (await db.execute(select(AuditLog.action))).scalars().all()
    assert "ingest_token_revoked" in actions

    assert await run(db, "revoke", "--id", "999999") == 1


@pytest.mark.asyncio
async def test_list_shows_tokens_without_secrets(db, capsys):
    branch = await make_branch(db)
    await run(db, "issue", "--branch", str(branch.id), "--name", "gw-list", "--source", "replay")
    token = capsys.readouterr().out.strip().splitlines()[-1]
    assert await run(db, "list") == 0
    out = capsys.readouterr().out
    assert "gw-list" in out
    assert token not in out


@pytest.mark.asyncio
async def test_map_point_creates_equipment_and_point_with_catalog_unit(db):
    branch = await make_branch(db)
    code = await run(
        db, "map-point", "--branch", str(branch.id), "--key", "compressor-1/vibration_rms",
        "--parameter", "vibration_rms", "--source", "replay",
    )
    assert code == 0
    point = (
        await db.execute(
            select(MonitoringPoint).where(
                MonitoringPoint.external_key == "compressor-1/vibration_rms"
            )
        )
    ).scalar_one()
    assert point.source == "replay"
    assert point.unit == "mm/s"
    eq = await db.get(Equipment, point.equipment_id)
    assert eq is not None
    assert eq.branch_id == branch.id
    assert eq.kind == "compressor"


@pytest.mark.asyncio
async def test_map_point_panel_current_adds_derived_phase_load_sibling(db):
    branch = await make_branch(db)
    code = await run(
        db, "map-point", "--branch", str(branch.id), "--key", "panel-main/current_l1",
        "--parameter", "panel_current_l1", "--source", "replay", "--rated-current-a", "200",
    )
    assert code == 0
    points = (
        await db.execute(select(MonitoringPoint).order_by(MonitoringPoint.id))
    ).scalars().all()
    by_param = {p.parameter: p for p in points}
    assert by_param["panel_current_l1"].unit == "A"
    assert by_param["panel_current_l1"].external_key == "panel-main/current_l1"
    sibling = by_param["phase_load_l1"]
    assert sibling.source == "replay"
    assert sibling.external_key is None
    assert sibling.equipment_id == by_param["panel_current_l1"].equipment_id
    eq = await db.get(Equipment, sibling.equipment_id)
    assert eq is not None
    assert eq.kind == "panel_main"
    assert eq.baseline["rated_current_a"] == 200.0

    # a second phase lands on the SAME panel equipment
    await run(
        db, "map-point", "--branch", str(branch.id), "--key", "panel-main/current_l2",
        "--parameter", "panel_current_l2", "--source", "replay",
    )
    l2 = (
        await db.execute(
            select(MonitoringPoint).where(MonitoringPoint.parameter == "panel_current_l2")
        )
    ).scalar_one()
    assert l2.equipment_id == sibling.equipment_id


@pytest.mark.asyncio
async def test_map_point_refuses_duplicate_key_in_branch_and_sim_source(db, capsys):
    branch = await make_branch(db)
    args = [
        "map-point", "--branch", str(branch.id), "--key", "compressor-1/vibration_rms",
        "--parameter", "vibration_rms", "--source", "replay",
    ]
    assert await run(db, *args) == 0
    assert await run(db, *args) == 1
    assert "already mapped" in capsys.readouterr().err

    other = await make_branch(db)
    args[2] = str(other.id)
    assert await run(db, *args) == 0  # keys are branch-relative

    with pytest.raises(SystemExit):
        await run(
            db, "map-point", "--branch", str(branch.id), "--key", "x/y",
            "--parameter", "vibration_rms", "--source", "sim",
        )


@pytest.mark.asyncio
async def test_map_point_refuses_device_source_on_replay_only_instance(db, capsys, monkeypatch):
    monkeypatch.setattr(cli.settings, "ingest_allowed_sources", "replay")
    branch = await make_branch(db)
    code = await run(
        db, "map-point", "--branch", str(branch.id), "--key", "compressor-1/vibration_rms",
        "--parameter", "vibration_rms", "--source", "device",
    )
    assert code == 1
    assert (await db.execute(select(MonitoringPoint))).scalars().all() == []


# --- add-branch: an empty branch for ingest points (public demo replay branch) ---


@pytest.mark.asyncio
async def test_add_branch_creates_an_empty_branch_and_prints_its_id(db, capsys):
    name = f"סניף שידור חוזר — {uuid4()}"
    code = await run(db, "add-branch", "--name", name, "--region", "מרכז")
    assert code == 0

    branch = (await db.execute(select(Branch).where(Branch.name == name))).scalar_one()
    assert branch.region == Region.CENTER
    assert branch.size == BranchSize.SMALL
    assert capsys.readouterr().out.strip().splitlines()[-1] == str(branch.id)
    # no simulated equipment: every point it will ever get comes from map-point
    assert (
        await db.execute(select(Equipment).where(Equipment.branch_id == branch.id))
    ).scalars().all() == []
    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "ingest_branch_created"))
    ).scalar_one()
    assert audit.details == {"branch_id": branch.id, "name": name}


@pytest.mark.asyncio
async def test_add_branch_refuses_a_taken_name(db, capsys):
    branch = await make_branch(db)
    code = await run(db, "add-branch", "--name", branch.name, "--region", "מרכז")
    assert code == 1
    assert "already exists" in capsys.readouterr().err
    assert len((await db.execute(select(Branch))).scalars().all()) == 1
