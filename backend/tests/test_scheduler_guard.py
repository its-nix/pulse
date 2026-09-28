"""Scheduler gating and the simulator/rules split (ingestion spec §5).

`simulator_enabled=False` (the pilot instance) turns off the simulator's own
writes and demo machinery ONLY; rules, forecast, notifications, snapshots and
the gateway-liveness job keep running. Tests never start the scheduler.
"""

import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app import main
from app.engine.seed_thresholds import seed_if_empty
from app.main import should_start_scheduler
from app.models.finding import Finding
from app.models.fleet import (
    Branch,
    BranchSize,
    BuildingSystem,
    Equipment,
    MonitoringPoint,
    PointSource,
    Region,
)
from app.models.reading import Reading


def test_guard_false_in_test_env():
    with patch.dict(os.environ, {"ENV": "test"}):
        assert should_start_scheduler() is False


def test_guard_true_in_prod_even_with_simulator_disabled():
    with patch.dict(os.environ, {"ENV": "prod"}), patch("app.main.settings") as mock_settings:
        mock_settings.simulator_enabled = False
        assert should_start_scheduler() is True


def test_guard_true_in_prod_with_simulator():
    with patch.dict(os.environ, {"ENV": "prod"}), patch("app.main.settings") as mock_settings:
        mock_settings.simulator_enabled = True
        assert should_start_scheduler() is True


class _FakeScheduler:
    def __init__(self) -> None:
        self.jobs: list[str] = []

    def add_job(self, func, *args, **kwargs) -> None:
        self.jobs.append(func.__name__)


def _registered(*, simulator_enabled: bool, public_demo: bool) -> list[str]:
    fake = _FakeScheduler()
    with patch.object(main.settings, "simulator_enabled", simulator_enabled), patch.object(
        main.settings, "public_demo", public_demo
    ):
        main._register_jobs(fake)  # type: ignore[arg-type]
    return fake.jobs


def test_simulator_off_keeps_rules_forecast_notifications_snapshots_and_liveness():
    jobs = _registered(simulator_enabled=False, public_demo=True)
    for job in (
        "_run_tick_job",
        "_run_forecast_job",
        "_run_notify_maintenance_job",
        "_run_score_snapshot_job",
        "_run_gateway_liveness_job",
    ):
        assert job in jobs
    # re-seeding demo scenarios is simulator machinery
    assert "_run_public_demo_reseed_job" not in jobs


def test_simulator_on_registers_everything():
    jobs = _registered(simulator_enabled=True, public_demo=True)
    assert "_run_public_demo_reseed_job" in jobs
    assert "_run_gateway_liveness_job" in jobs


def _factory_for(db):
    @asynccontextmanager
    async def factory():
        yield db

    return factory


@pytest.mark.asyncio
async def test_tick_job_with_simulator_off_writes_nothing_but_still_runs_rules(db, monkeypatch):
    await seed_if_empty(db)
    branch = Branch(name=f"b-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    eq = Equipment(branch_id=branch.id, system=BuildingSystem.HVAC, kind="compressor", label="x")
    db.add(eq)
    await db.flush()
    sim = MonitoringPoint(equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=2.2)
    device = MonitoringPoint(
        equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=2.2,
        source=PointSource.DEVICE, external_key="compressor-1/vibration_rms",
    )
    db.add_all([sim, device])
    await db.flush()
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    db.add(Reading(ts=now, point_id=device.id, value=9.0, quality=0))
    await db.commit()

    monkeypatch.setattr(main, "SessionLocal", _factory_for(db))
    monkeypatch.setattr(main.settings, "simulator_enabled", False)
    await main._run_tick_job()

    count = select(func.count()).select_from(Reading).where(Reading.point_id == sim.id)
    sim_rows = (await db.execute(count)).scalar_one()
    assert sim_rows == 0
    findings = (await db.execute(select(Finding.monitoring_point_id))).scalars().all()
    assert findings == [device.id]
