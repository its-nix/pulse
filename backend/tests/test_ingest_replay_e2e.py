"""Contract fixture, end to end (ingestion spec §11): synth -> ingest ->
readings -> forecast -> finding, with neither package importing the other.

`tests/fixtures/ingest/compressor_bearing_14d.jsonl` holds the exact request
bodies `synth.replay` produced, and `…labels.jsonl` its ground-truth sidecar:

    cd synth && uv run python -m synth.replay --instance compressor-00050 \\
      --seed 50 --start 2026-09-01T00:00Z --days 14 --cadence 900 \\
      --equipment-key compressor-1 --panel-key panel-main \\
      --out ../backend/tests/fixtures/ingest/compressor_bearing_14d.jsonl

(15-minute cadence rather than the live 1/min keeps the committed fixture
under 0.5 MB; the forecaster reads hourly buckets either way.)

Posting 14 days of history at a fixed clock needs the 48 h max age relaxed —
the spec flags exactly this (§7 "tests relax it"); the relaxation is scoped
to this test via monkeypatch, never the product default.
"""

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.api import ingest as ingest_api
from app.engine.forecast import run_forecast
from app.engine.seed_thresholds import seed_if_empty
from app.ingest import cli
from app.ingest import service as ingest_service
from app.models.finding import Finding, FindingKind
from app.models.fleet import Branch, BranchSize, Equipment, MonitoringPoint, Region
from app.models.reading import Reading
from app.simulator.backfill import _refresh_caggs

FIXTURES = Path(__file__).parent / "fixtures" / "ingest"
BODIES = FIXTURES / "compressor_bearing_14d.jsonl"
LABELS = FIXTURES / "compressor_bearing_14d.labels.jsonl"
CLOCK = datetime(2026, 9, 15, 0, 0, tzinfo=UTC)  # the fixture's last timestamp
URL = "/api/ingest/v1/readings"


def session_factory_for(db):
    @asynccontextmanager
    async def factory():
        yield db

    return factory


async def cli_run(db, *argv: str) -> int:
    return await cli.main(list(argv), session_factory=session_factory_for(db))


async def point_id(db, branch_id: int, parameter: str) -> int:
    stmt = (
        select(MonitoringPoint.id)
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .where(Equipment.branch_id == branch_id, MonitoringPoint.parameter == parameter)
    )
    return (await db.execute(stmt)).scalar_one()


@pytest.mark.asyncio
async def test_replayed_bearing_wear_opens_a_trend_finding_matching_ground_truth(
    client, db, capsys, monkeypatch
):
    await seed_if_empty(db)
    branch = Branch(
        name=f"replay-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.commit()
    b = str(branch.id)
    mappings = [
        ("compressor-1/vibration_rms", "vibration_rms"),
        ("panel-main/current_l1", "panel_current_l1"),
        ("panel-main/current_l2", "panel_current_l2"),
        ("panel-main/current_l3", "panel_current_l3"),
    ]
    for key, parameter in mappings:
        extra = ["--rated-current-a", "100"] if parameter == "panel_current_l1" else []
        assert await cli_run(
            db, "map-point", "--branch", b, "--key", key, "--parameter", parameter,
            "--source", "replay", *extra,
        ) == 0
    assert await cli_run(db, "issue", "--branch", b, "--name", "replay", "--source", "replay") == 0
    token = capsys.readouterr().out.strip().splitlines()[-1]
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    monkeypatch.setattr(ingest_api, "_now", lambda: CLOCK)
    monkeypatch.setattr(ingest_service.settings, "ingest_max_age_hours", 15 * 24.0)

    bodies = BODIES.read_text().splitlines()
    assert len(bodies) >= 2  # exercises batching
    total = 0
    for raw in bodies:
        resp = await client.post(URL, content=raw, headers=headers)
        assert resp.status_code == 200, resp.text
        out = resp.json()
        assert out["rejected"] == []
        assert out["duplicates"] == 0
        total += out["accepted"]
    assert total == sum(len(json.loads(raw)["readings"]) for raw in bodies)

    # a retried backlog is a no-op
    again = await client.post(URL, content=bodies[0], headers=headers)
    assert again.json()["accepted"] == 0
    assert again.json()["duplicates"] == len(json.loads(bodies[0])["readings"])

    # derived %-load lands on all three phases (the rating is per panel)
    n_ts = len(LABELS.read_text().splitlines())
    count = select(func.count()).select_from(Reading)
    for phase in ("phase_load_l1", "phase_load_l2", "phase_load_l3"):
        derived = await point_id(db, branch.id, phase)
        assert (await db.execute(count.where(Reading.point_id == derived))).scalar_one() == n_ts

    # forecast over readings_hourly, exactly as for any other point. In
    # production the cagg refresh policy (3-day window) re-materializes late
    # rows via TimescaleDB's invalidation log; here an earlier test may have
    # already materialized past this fixture's dates, so refresh explicitly
    # (same as tests/test_forecast.py).
    await _refresh_caggs(db)
    await run_forecast(db, now=CLOCK)
    vib = await point_id(db, branch.id, "vibration_rms")
    finding = (
        await db.execute(
            select(Finding).where(
                Finding.monitoring_point_id == vib,
                Finding.kind == FindingKind.TREND,
                Finding.closed_at.is_(None),
            )
        )
    ).scalar_one()
    eta = datetime.fromisoformat(finding.details["eta_iso"])
    eta_days = (eta - CLOCK).total_seconds() / 86_400

    truth = json.loads(LABELS.read_text().splitlines()[-1])
    assert truth["ts"] == "2026-09-15T00:00:00Z"
    assert truth["fault_type"] == "bearing_wear"
    rul_days = truth["rul_days"]
    # The engine fits a straight line to the last 7 days; the true wear curve
    # accelerates, so the linear ETA lands somewhat after the true crossing.
    # Tolerance: within a factor of two of ground truth.
    assert rul_days / 2 <= eta_days <= rul_days * 2, (eta_days, rul_days)
