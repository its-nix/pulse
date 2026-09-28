"""Plan 7 Task 4: the logical demo reset — the "big one". Builds a full
scenario mess (run + overlaid readings + finding/alert/work order +
deliveries + outbox + threshold override), resets, and asserts the exact
deletion scope the brief's CONTROLLER DECISION specifies, plus mandate e
(no dedup window blocks an immediate re-trigger).
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.demo import service
from app.engine.alerts import sync_alerts
from app.engine.rules import evaluate_tick
from app.engine.seed_thresholds import DEFAULT_THRESHOLDS, seed_if_empty
from app.models.alert import Alert, AlertStatus
from app.models.audit import AuditLog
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
from app.models.notification import MuteRule, NotificationDelivery, OutboxMessage
from app.models.reading import Reading
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.threshold import ThresholdConfig
from app.models.user import Role, User
from app.models.workorder import (
    Assignee,
    AssigneeKind,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)
from app.simulator.overlay import load_active_runs
from app.simulator.tick import run_tick
from tests.helpers import login_as

# Relative to the real clock, not a fixed date: reset clamps `since` to no
# earlier than now - 7 days, so a pinned date silently falls outside the reset
# window a week after it was written. Two days back at noon keeps NOW + 2h in
# the past and NOW - 1d inside the floor at any time of day.
NOW = (datetime.now(UTC) - timedelta(days=2)).replace(hour=12, minute=0, second=0, microsecond=0)


async def make_branch(db, region: Region = Region.CENTER, name: str | None = None) -> Branch:
    branch = Branch(
        name=name or f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x"
    )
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


async def make_point(db, equipment: Equipment, parameter: str, nominal: float) -> MonitoringPoint:
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter=parameter, unit="mm/s", nominal=nominal
    )
    db.add(point)
    await db.flush()
    return point


async def user_id_for(db, username: str) -> int:
    return (await db.execute(select(User.id).where(User.username == username))).scalar_one()


async def build_scenario_mess(db, *, user_id: int) -> dict:
    """Trigger a run, tick it into a crossing + alert, close via a work order
    (deliveries/outbox get created along the way), and add a threshold
    override — everything a real demo session accumulates.

    Also seeds an UNRELATED branch with its own healthy readings in the same
    time window, to prove reset doesn't touch it.
    """
    await seed_if_empty(db)

    branch = await make_branch(db, name="branch-mess")
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    point = await make_point(db, equipment, "vibration_rms", 2.2)

    other_branch = await make_branch(db, name="branch-untouched")
    other_equipment = await make_equipment(db, other_branch, system=BuildingSystem.HVAC)
    other_point = await make_point(db, other_equipment, "vibration_rms", 2.2)
    await db.commit()

    other_ts = NOW + timedelta(minutes=1)
    db.add(Reading(ts=other_ts, point_id=other_point.id, value=2.3, quality=0))
    await db.commit()

    warp = 2016.0
    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=warp, created_by=user_id, now=NOW,
    )

    crossing_now = NOW + timedelta(hours=1)
    runs_by_equipment, _outage = await load_active_runs(db)
    await run_tick(db, seed=1, now=crossing_now, runs_by_equipment=runs_by_equipment)
    await evaluate_tick(db, now=crossing_now)
    await sync_alerts(db, now=crossing_now)

    finding = (
        await db.execute(
            select(Finding).where(
                Finding.monitoring_point_id == point.id, Finding.closed_at.is_(None)
            )
        )
    ).scalar_one()
    alert = (await db.execute(select(Alert).where(Alert.finding_id == finding.id))).scalar_one()
    assert alert.status == AlertStatus.OPEN

    # A NotificationDelivery + OutboxMessage should already exist from
    # sync_alerts's caller chain in a real tick, but this test drives the
    # engine functions directly (not the scheduler), so seed them explicitly
    # to exercise the reset's deletion of those tables too.
    recipient = User(
        username=f"recip-{uuid4()}", password_hash="x", totp_secret="s",
        role=Role.NATIONAL_MANAGER, display_name="נמען",
    )
    db.add(recipient)
    await db.flush()
    delivery = NotificationDelivery(
        alert_id=alert.id, user_id=recipient.id, channel="in_app", kind="initial",
        status="delivered", created_at=crossing_now, delivered_at=crossing_now,
    )
    db.add(delivery)
    outbox = OutboxMessage(
        alert_id=alert.id, user_id=recipient.id, channel="email", recipient=recipient.username,
        subject="x", body="x", created_at=crossing_now,
    )
    db.add(outbox)

    assignee = Assignee(
        name="קבלן", kind=AssigneeKind.CONTRACTOR,
        disciplines=[Discipline.HVAC.value], regions=[branch.region.value],
    )
    db.add(assignee)
    await db.flush()

    work_order_close_at = crossing_now + timedelta(minutes=10)
    work_order = WorkOrder(
        branch_id=branch.id, day=work_order_close_at.date(), discipline=Discipline.HVAC,
        type=WorkOrderType.AI, status=WorkOrderStatus.DONE,
        window_start=work_order_close_at.time().replace(microsecond=0),
        window_end=work_order_close_at.time().replace(microsecond=0),
        duration_est_min=60, assignee_id=assignee.id, alert_id=alert.id,
        created_by=user_id, created_at=work_order_close_at, closed_at=work_order_close_at,
    )
    db.add(work_order)

    alert.status = AlertStatus.CLOSED
    alert.closed_at = work_order_close_at
    alert.closed_reason = "work_order"

    mute_rule = MuteRule(
        equipment_id=equipment.id, created_by=user_id, reason="בדיקה",
        starts_at=crossing_now, ends_at=crossing_now + timedelta(days=1),
        created_at=crossing_now,
    )
    db.add(mute_rule)
    await db.commit()

    override = ThresholdConfig(
        parameter="vibration_rms", equipment_id=equipment.id, warning=3.0, critical=5.0,
        extra={}, updated_by="national",
    )
    db.add(override)
    default_row = (
        await db.execute(
            select(ThresholdConfig).where(
                ThresholdConfig.parameter == "vibration_rms", ThresholdConfig.equipment_id.is_(None)
            )
        )
    ).scalar_one()
    default_row.warning = 999.0  # tampered — reset must restore §9.2 verbatim
    await db.commit()

    recovered = await service.auto_recover_from_work_orders(db, now=work_order_close_at)
    assert recovered == 1

    return {
        "branch": branch, "equipment": equipment, "point": point,
        "other_branch": other_branch, "other_point": other_point, "other_ts": other_ts,
        "run": run, "finding": finding, "alert": alert, "work_order": work_order,
        "mute_rule": mute_rule, "started_at": NOW,
    }


@pytest.mark.asyncio
async def test_full_reset_deletion_scope(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    user_id = await user_id_for(db, "national")
    mess = await build_scenario_mess(db, user_id=user_id)

    resp = await client.post("/api/demo/reset", json={})
    assert resp.status_code == 200
    counts = resp.json()

    # --- 1. no active/recovering runs, no warp tags -------------------------
    active = await service.active_runs(db)
    assert active == []
    await db.refresh(mess["equipment"])
    assert "warp" not in mess["equipment"].baseline

    run = await db.get(ScenarioRun, mess["run"].id)
    assert run.status in (ScenarioStatus.COMPLETED, ScenarioStatus.ABORTED)

    # --- 2. scenario-window readings gone for affected equipment's point ----
    remaining = (
        await db.execute(
            select(func.count()).select_from(Reading).where(Reading.point_id == mess["point"].id)
        )
    ).scalar_one()
    assert remaining == 0

    # --- while another branch's readings are intact -------------------------
    # (the tick also wrote its own healthy reading for `other_point` at
    # `crossing_now` — that one and the manually-seeded `other_ts` one must
    # BOTH survive, since `other_branch`/`other_point` were never touched by
    # any scenario run.)
    other_remaining = (
        await db.execute(
            select(Reading.ts).where(Reading.point_id == mess["other_point"].id)
        )
    ).scalars().all()
    assert mess["other_ts"] in other_remaining
    assert len(other_remaining) >= 1

    # --- 3. findings/alerts/orders/deliveries/outbox gone for affected branch
    assert (await db.get(Finding, mess["finding"].id)) is None
    assert (await db.get(Alert, mess["alert"].id)) is None
    assert (await db.get(WorkOrder, mess["work_order"].id)) is None
    assert (
        await db.execute(select(NotificationDelivery))
    ).scalars().all() == []
    assert (await db.execute(select(OutboxMessage))).scalars().all() == []
    assert (await db.get(MuteRule, mess["mute_rule"].id)) is None

    # --- 4. thresholds verbatim §9.2 -----------------------------------------
    overrides = (
        await db.execute(
            select(ThresholdConfig).where(ThresholdConfig.equipment_id.is_not(None))
        )
    ).scalars().all()
    assert overrides == []
    seeded = {
        row.parameter: (row.warning, row.critical)
        for row in (
            await db.execute(
                select(ThresholdConfig).where(ThresholdConfig.equipment_id.is_(None))
            )
        ).scalars().all()
    }
    expected = {s.parameter: (s.warning, s.critical) for s in DEFAULT_THRESHOLDS}
    assert seeded == expected

    # --- 5. audit row with counts --------------------------------------------
    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "demo_reset"))
    ).scalar_one()
    assert audit.actor == "national"
    assert audit.details["findings_deleted"] >= 1
    assert audit.details["alerts_deleted"] >= 1
    assert audit.details["work_orders_deleted"] >= 1
    assert audit.details["readings_deleted"] >= 1
    assert counts["findings_deleted"] == audit.details["findings_deleted"]

    # --- demo-session audit rows themselves are KEPT (honesty) --------------
    all_audit = (await db.execute(select(func.count()).select_from(AuditLog))).scalar_one()
    assert all_audit > 1  # scenario_triggered, scenario_auto_recovery, demo_reset, etc. all survive


@pytest.mark.asyncio
async def test_reset_never_deletes_non_sim_readings(client, db):
    """Ingestion spec §5: the demo reset is the one code path that deletes
    readings, so it must never touch a `replay`/`device` point — even one on
    equipment a scenario touched, inside the reset window."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    user_id = await user_id_for(db, "national")
    mess = await build_scenario_mess(db, user_id=user_id)

    evidence = MonitoringPoint(
        equipment_id=mess["equipment"].id,
        parameter="vibration_rms",
        unit="mm/s",
        nominal=2.2,
        source=PointSource.DEVICE,
        external_key="compressor-1/vibration_rms",
    )
    db.add(evidence)
    await db.flush()
    evidence_ts = NOW + timedelta(minutes=30)
    db.add(Reading(ts=evidence_ts, point_id=evidence.id, value=3.1, quality=0))
    await db.commit()

    resp = await client.post("/api/demo/reset", json={})
    assert resp.status_code == 200

    sim_left = (
        await db.execute(
            select(func.count()).select_from(Reading).where(Reading.point_id == mess["point"].id)
        )
    ).scalar_one()
    assert sim_left == 0
    kept = (
        await db.execute(select(Reading.ts).where(Reading.point_id == evidence.id))
    ).scalars().all()
    assert kept == [evidence_ts]


@pytest.mark.asyncio
async def test_reset_then_immediate_retrigger_alerts_again(client, db):
    """P6 mandate e -- but read closely (Task 4 review I3): this proves reset
    clears a still-OPEN *Finding* that would otherwise block a retrigger
    (`build_scenario_mess`'s Alert is CLOSED via work order before reset
    runs, but its Finding is never closed), NOT that reset clears a
    dedup-eligible *Alert*/dedup window -- a CLOSED alert was never
    dedup-eligible in the first place (`_find_dedup_target` only matches
    `Alert.status == OPEN`). See `test_reset_clears_open_alert_dedup_window`
    below for the actual dedup-window case mandate e describes."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    user_id = await user_id_for(db, "national")
    mess = await build_scenario_mess(db, user_id=user_id)

    resp = await client.post("/api/demo/reset", json={})
    assert resp.status_code == 200

    retrigger_at = NOW + timedelta(hours=2)
    run2 = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=mess["branch"].id,
        equipment_id=mess["equipment"].id, warp_factor=2016.0,
        created_by=user_id, now=retrigger_at,
    )
    assert run2.id != mess["run"].id

    crossing_now = retrigger_at + timedelta(hours=1)
    runs_by_equipment, _outage = await load_active_runs(db)
    await run_tick(db, seed=1, now=crossing_now, runs_by_equipment=runs_by_equipment)
    outcome = await evaluate_tick(db, now=crossing_now)
    assert outcome.opened == 1  # a brand-new finding opens, nothing pre-blocks it

    alert_outcome = await sync_alerts(db, now=crossing_now)
    assert alert_outcome.opened == 1
    assert alert_outcome.deduped == 0  # no stale dedup window survived the reset

    new_alert = (
        await db.execute(
            select(Alert).where(
                Alert.equipment_id == mess["equipment"].id, Alert.status == AlertStatus.OPEN
            )
        )
    ).scalar_one()
    assert new_alert.severity == "critical"


@pytest.mark.asyncio
async def test_reset_clears_open_alert_dedup_window(client, db):
    """P6 mandate e, the actual claim (Task 4 review I3): leave the Alert
    genuinely OPEN (dedup-eligible: same equipment + rule + mapped severity)
    going into reset, then retrigger and force an immediate crossing --
    skipping the storyline's simulated ramp so the retrigger's timing is
    fully controlled here, landing well inside the 1h dedup window relative
    to the pre-reset alert's `last_seen_at` -- and assert a brand-new OPEN
    alert is created, not folded into a ghost of the deleted one.
    """
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    user_id = await user_id_for(db, "national")
    await seed_if_empty(db)

    branch = await make_branch(db, name="branch-open-dedup")
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    point = await make_point(db, equipment, "vibration_rms", 2.2)
    await db.commit()

    await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=2016.0, created_by=user_id, now=NOW,
    )

    # Force values: write a Reading directly instead of waiting out the
    # storyline's simulated ramp, so this test controls exactly when the
    # pre-reset alert's `last_seen_at` lands.
    crossing_now = NOW + timedelta(minutes=5)
    db.add(Reading(ts=crossing_now, point_id=point.id, value=9.0, quality=0))
    await db.commit()
    await evaluate_tick(db, now=crossing_now)
    outcome1 = await sync_alerts(db, now=crossing_now)
    assert outcome1.opened == 1

    open_alert = (
        await db.execute(
            select(Alert).where(
                Alert.equipment_id == equipment.id, Alert.status == AlertStatus.OPEN
            )
        )
    ).scalar_one()
    assert open_alert.severity == "critical"  # same key a retrigger below will produce

    resp = await client.post("/api/demo/reset", json={})
    assert resp.status_code == 200

    # The dedup-eligible OPEN alert is actually gone, not merely closed.
    assert (await db.get(Alert, open_alert.id)) is None

    await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=2016.0, created_by=user_id,
        now=crossing_now + timedelta(minutes=1),
    )
    retrigger_crossing = crossing_now + timedelta(minutes=30)  # inside the 1h dedup window
    db.add(Reading(ts=retrigger_crossing, point_id=point.id, value=9.0, quality=0))
    await db.commit()
    outcome2 = await evaluate_tick(db, now=retrigger_crossing)
    assert outcome2.opened == 1  # brand-new Finding, nothing pre-blocks it

    alert_outcome2 = await sync_alerts(db, now=retrigger_crossing)
    assert alert_outcome2.opened == 1
    assert alert_outcome2.deduped == 0  # NOT folded into a ghost of the deleted OPEN alert

    open_alerts = (
        await db.execute(
            select(Alert).where(
                Alert.equipment_id == equipment.id, Alert.status == AlertStatus.OPEN
            )
        )
    ).scalars().all()
    assert len(open_alerts) == 1
    new_alert = open_alerts[0]
    assert new_alert.id != open_alert.id
    assert new_alert.severity == "critical"
    assert new_alert.repeat_count == 1  # not incremented via dedup


@pytest.mark.asyncio
async def test_reset_with_no_runs_falls_back_to_24h_window(client, db):
    """No active/recovering/recently-ended runs at all -> `since` falls back
    to 24h ago (documented fallback), and the reset is still a safe no-op
    that restores thresholds."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    resp = await client.post("/api/demo/reset", json={})
    assert resp.status_code == 200
    counts = resp.json()
    assert counts["runs_completed"] == 0
    assert counts["branches_affected"] == []

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "demo_reset"))
    ).scalar_one()
    since = datetime.fromisoformat(audit.details["since"])
    # `now` at API layer is real wall-clock; just assert it's ~24h before "now".
    assert (datetime.now(UTC) - since) < timedelta(hours=25)
    assert (datetime.now(UTC) - since) > timedelta(hours=23)


@pytest.mark.asyncio
async def test_reset_respects_explicit_since(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    user_id = await user_id_for(db, "national")
    mess = await build_scenario_mess(db, user_id=user_id)

    # An explicit `since` set to well before the scenario started still
    # affects the same branch (findings/alerts opened_at is inside the window
    # regardless of the earlier bound) — this test only exercises that a
    # caller-provided `since` is honored and echoed back.
    explicit_since = NOW - timedelta(days=1)
    resp = await client.post(
        "/api/demo/reset", json={"since": explicit_since.isoformat()}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert datetime.fromisoformat(body["since"]) == explicit_since
    assert body["since_clamped"] is False

    assert (await db.get(Alert, mess["alert"].id)) is None


@pytest.mark.asyncio
async def test_reset_since_floor_clamps_stale_value(client, db):
    """Task 4 review Critical 1: an old/typo'd `since` (e.g. epoch, or a
    prior demo session's leftover timestamp) must not be able to reach
    further back than 7 days no matter what the caller passes --
    `perform_reset` clamps it and reports the clamp so the caller/audit trail
    both know the supplied value was overridden."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    ancient_since = datetime(1970, 1, 1, tzinfo=UTC)
    resp = await client.post("/api/demo/reset", json={"since": ancient_since.isoformat()})
    assert resp.status_code == 200
    body = resp.json()
    assert body["since_clamped"] is True
    clamped_since = datetime.fromisoformat(body["since"])
    assert clamped_since > ancient_since
    assert (datetime.now(UTC) - clamped_since) <= timedelta(days=7, minutes=5)

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "demo_reset"))
    ).scalar_one()
    assert audit.details["since_clamped"] is True


@pytest.mark.asyncio
async def test_reset_mid_failure_returns_500_with_failed_phase(client, db, monkeypatch):
    """Task 4 review Important I1: a mid-reset exception must surface as a
    500 naming the phase that failed and telling the caller re-running is
    the correct recovery step, not a bare/opaque error."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    import app.engine.seed_thresholds as seed_thresholds

    async def _boom(db, *, commit=True):
        raise RuntimeError("simulated threshold-seed failure")

    monkeypatch.setattr(seed_thresholds, "seed_defaults", _boom)

    resp = await client.post("/api/demo/reset", json={})
    assert resp.status_code == 500
    detail = resp.json()["detail"]
    assert "6_threshold_restore" in detail
    assert "Re-running" in detail


@pytest.mark.asyncio
async def test_reset_rejects_future_since_with_422(client, db):
    """Task 4 re-review HIGH: a future `since` must be rejected up front, not
    silently accepted (every deletion window ends up empty for a near-future
    value) or left to crash deep inside the CAgg refresh for a far-future
    one."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    future_since = datetime.now(UTC) + timedelta(hours=2)
    resp = await client.post("/api/demo/reset", json={"since": future_since.isoformat()})
    assert resp.status_code == 422
    assert "future" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_reset_rejects_naive_since_with_422(client, db):
    """Task 4 re-review LOW2: a naive (no-tzinfo) `since` must surface as a
    clean 422, not an unhandled `TypeError` from comparing offset-naive and
    offset-aware datetimes."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    resp = await client.post("/api/demo/reset", json={"since": "2026-07-10T10:00:00"})
    assert resp.status_code == 422
    assert "timezone" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_reset_future_since_runs_no_phase_at_all(client, db):
    """Task 4 re-review HIGH, the exact reproduced silent-false-success
    scenario: with the old (route-only) guard removed, a near-future `since`
    must now be rejected by `perform_reset` itself BEFORE phase (1) touches
    anything -- previously this returned 200 with `runs_completed: 1` and
    `threshold_defaults_reset: 13` (real work) alongside every deletion count
    at 0 (because `since > now` made every `>= since` window empty). Assert
    the 422 fires before any of that: the run is still ACTIVE and the
    tampered threshold default is untouched."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    user_id = await user_id_for(db, "national")
    await seed_if_empty(db)

    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    await db.commit()

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=2016.0, created_by=user_id, now=NOW,
    )

    default_row = (
        await db.execute(
            select(ThresholdConfig).where(
                ThresholdConfig.parameter == "vibration_rms", ThresholdConfig.equipment_id.is_(None)
            )
        )
    ).scalar_one()
    default_row.warning = 999.0  # tampered -- must still be tampered after the rejected reset
    await db.commit()

    near_future_since = datetime.now(UTC) + timedelta(hours=2)
    resp = await client.post("/api/demo/reset", json={"since": near_future_since.isoformat()})
    assert resp.status_code == 422

    await db.refresh(run)
    assert run.status == ScenarioStatus.ACTIVE

    await db.refresh(default_row)
    assert default_row.warning == 999.0

    audit_count = (
        await db.execute(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "demo_reset")
        )
    ).scalar_one()
    assert audit_count == 0
