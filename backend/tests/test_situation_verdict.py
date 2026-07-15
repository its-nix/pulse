"""Deterministic Hebrew verdict summarizer tests (Plan 10 Task 2).

Local `make_*` factories, mirroring `test_situation_scope.py`/
`test_workplan_api.py`'s convention: exercise `build_verdict` directly
against the `db` fixture, not through the HTTP client (the endpoint itself
is Task 6's concern).
"""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app.api.situation_models import ScopeLevel
from app.core.security import hash_password, new_totp_secret
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.score_snapshot import ScoreSnapshot
from app.models.user import Role, User
from app.situation.scope import Scope
from app.situation.verdict import build_verdict

IL_TZ = ZoneInfo("Asia/Jerusalem")


def today_il() -> date:
    """Mirrors `test_workplan_api.py`'s helper: `build_verdict` reads the
    real wall clock (no injectable clock in this repo), so trend-delta
    fixtures must be seeded relative to this, not a fixed constant.
    """
    return datetime.now(UTC).astimezone(IL_TZ).date()


# --- local factories -----------------------------------------------------------


async def make_branch(
    db, region: Region = Region.CENTER, size: BranchSize = BranchSize.SMALL
) -> Branch:
    branch = Branch(
        name=f"branch-{uuid4()}-{region}", region=region, size=size, address="x"
    )
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(
    db, branch: Branch, system: BuildingSystem = BuildingSystem.HVAC, label: str = "מדחס 1"
) -> Equipment:
    eq = Equipment(branch_id=branch.id, system=system, kind="compressor", label=label, baseline={})
    db.add(eq)
    await db.flush()
    return eq


async def add_finding(
    db,
    equipment: Equipment,
    severity: FindingSeverity,
    *,
    kind: FindingKind = FindingKind.RULE,
    details: dict | None = None,
) -> Finding:
    point = MonitoringPoint(equipment_id=equipment.id, parameter="p", unit="u", nominal=1.0)
    db.add(point)
    await db.flush()
    finding = Finding(
        monitoring_point_id=point.id, kind=kind, severity=severity, details=details or {}
    )
    db.add(finding)
    await db.flush()
    return finding


async def make_user(db, role: Role = Role.NATIONAL_MANAGER, region: str | None = None) -> User:
    user = User(
        username=f"user-{uuid4()}",
        password_hash=hash_password("x"),
        totp_secret=new_totp_secret(),
        role=role,
        region=region,
        display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    return user


async def make_critical_hvac(db, branch: Branch, count: int) -> None:
    """`count` open CRITICAL findings on a single HVAC equipment — the
    cheapest deterministic way to move a branch's overall score across a
    band threshold (HVAC carries the largest system weight, 0.35): 2 ->
    orange (79.0), 3 -> red (68.5), per `app.scoring.health`'s frozen
    weights/deductions.
    """
    eq = await make_equipment(db, branch)
    for _ in range(count):
        await add_finding(db, eq, FindingSeverity.CRITICAL)


# --- leaf sentence: trend finding ------------------------------------------------


@pytest.mark.asyncio
async def test_branch_trend_finding_sentence_names_days_using_simulated_eta(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch, label="מדחס 2")
    user = await make_user(db)
    now = datetime.now(UTC)
    eta_real = now + timedelta(days=20)
    eta_simulated = now + timedelta(days=9, hours=2)
    await add_finding(
        db,
        eq,
        FindingSeverity.TREND,
        kind=FindingKind.TREND,
        details={
            "rule": "trend",
            "parameter": "vibration_rms",
            "slope_per_hour": 0.02,
            "eta_iso": eta_real.isoformat(),
            "eta_simulated_iso": eta_simulated.isoformat(),
            "confidence": 0.95,
            "threshold": 5.0,
        },
    )
    await db.commit()

    verdict = await build_verdict(
        db, Scope(level=ScopeLevel.BRANCH, branch_id=branch.id), [branch.id], user
    )

    assert "מדחס 2" in verdict.sentence
    assert "~9 ימים" in verdict.sentence
    assert "~20" not in verdict.sentence
    # leaf kpis are now populated from the branch's own scores: no open alerts
    # (this is a TREND finding), but one system is affected by the open trend.
    assert [k.label for k in verdict.kpis] == ["קריטי פתוח", "אזהרות", "מערכות מושפעות"]
    assert verdict.kpis[0].value == "0"
    assert verdict.kpis[1].value == "0"
    assert verdict.kpis[2].value == "1"


# --- healthy national --------------------------------------------------------------


@pytest.mark.asyncio
async def test_healthy_national_all_green_sentence_and_zeroed_kpis(db):
    b1 = await make_branch(db)
    b2 = await make_branch(db)
    user = await make_user(db)
    await db.commit()

    verdict = await build_verdict(
        db, Scope(level=ScopeLevel.NATIONAL), [b1.id, b2.id], user
    )

    assert verdict.title == "הצי הארצי"
    assert verdict.sentence == "הצי הארצי תקין."
    assert "סניפים" not in verdict.sentence
    assert verdict.band == "green"
    assert len(verdict.kpis) == 3
    assert verdict.kpis[0].value == "0"
    assert verdict.kpis[1].value == "0"
    assert verdict.kpis[2].value.startswith("₪")


# --- crit/warn counts scoped to branch_ids ------------------------------------------


@pytest.mark.asyncio
async def test_crit_warn_kpi_counts_scoped_to_branch_ids(db):
    in_scope = await make_branch(db)
    out_of_scope = await make_branch(db)
    eq_in = await make_equipment(db, in_scope)
    eq_out = await make_equipment(db, out_of_scope)
    user = await make_user(db)

    await add_finding(db, eq_in, FindingSeverity.CRITICAL)
    await add_finding(db, eq_in, FindingSeverity.CRITICAL)
    await add_finding(db, eq_in, FindingSeverity.WARNING)
    for _ in range(5):
        await add_finding(db, eq_out, FindingSeverity.CRITICAL)
    await db.commit()

    verdict = await build_verdict(
        db, Scope(level=ScopeLevel.NATIONAL), [in_scope.id], user
    )

    assert verdict.kpis[0].label == "קריטי פתוח"
    assert verdict.kpis[0].value == "2"
    assert verdict.kpis[0].tone == "red"
    assert verdict.kpis[1].label == "אזהרות"
    assert verdict.kpis[1].value == "1"
    assert verdict.kpis[1].tone == "orange"
    assert verdict.kpis[2].tone == "neutral"


# --- trend delta ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_trend_delta_up_from_prior_snapshot(db):
    branch = await make_branch(db)
    user = await make_user(db)
    db.add(
        ScoreSnapshot(
            branch_id=branch.id, score=90.0, band="green", ts=today_il() - timedelta(days=1)
        )
    )
    await db.commit()

    verdict = await build_verdict(
        db, Scope(level=ScopeLevel.BRANCH, branch_id=branch.id), [branch.id], user
    )

    assert verdict.score == 100.0
    assert verdict.trend_delta == 10.0
    assert verdict.trend_label == "עלה ▴"


@pytest.mark.asyncio
async def test_trend_delta_down_from_prior_snapshot(db):
    branch = await make_branch(db)
    user = await make_user(db)
    await make_critical_hvac(db, branch, 1)  # -> 89.5, still green but < 100
    db.add(
        ScoreSnapshot(
            branch_id=branch.id, score=100.0, band="green", ts=today_il() - timedelta(days=1)
        )
    )
    await db.commit()

    verdict = await build_verdict(
        db, Scope(level=ScopeLevel.BRANCH, branch_id=branch.id), [branch.id], user
    )

    assert verdict.score == 89.5
    assert verdict.trend_delta == -10.5
    assert verdict.trend_label == "ירד מ‑100 ▾"


@pytest.mark.asyncio
async def test_trend_delta_none_without_prior_snapshot(db):
    branch = await make_branch(db)
    user = await make_user(db)
    await db.commit()

    verdict = await build_verdict(
        db, Scope(level=ScopeLevel.BRANCH, branch_id=branch.id), [branch.id], user
    )

    assert verdict.trend_delta is None
    assert verdict.trend_label == "יציב"


# --- aggregate kpis: tones + savings; leaf kpis empty ---------------------------------


@pytest.mark.asyncio
async def test_aggregate_kpis_have_tones_and_savings_entry(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    user = await make_user(db)
    await add_finding(db, eq, FindingSeverity.CRITICAL)
    await add_finding(db, eq, FindingSeverity.WARNING)
    await db.commit()

    verdict = await build_verdict(db, Scope(level=ScopeLevel.NATIONAL), [branch.id], user)

    assert [k.tone for k in verdict.kpis] == ["red", "orange", "neutral"]
    assert verdict.kpis[2].value.startswith("₪")


@pytest.mark.asyncio
async def test_leaf_kpis_populated_from_branch_scores(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    user = await make_user(db)
    await add_finding(db, eq, FindingSeverity.CRITICAL)
    await add_finding(db, eq, FindingSeverity.CRITICAL)
    await add_finding(db, eq, FindingSeverity.WARNING)
    await db.commit()

    verdict = await build_verdict(
        db, Scope(level=ScopeLevel.BRANCH, branch_id=branch.id), [branch.id], user
    )

    assert [k.label for k in verdict.kpis] == ["קריטי פתוח", "אזהרות", "מערכות מושפעות"]
    assert [k.tone for k in verdict.kpis] == ["red", "orange", "neutral"]
    assert verdict.kpis[0].value == "2"
    assert verdict.kpis[1].value == "1"
    # a single affected system (HVAC) carries all the open findings
    assert verdict.kpis[2].value == "1"


@pytest.mark.asyncio
async def test_leaf_kpis_scoped_to_branch_ids(db):
    in_scope = await make_branch(db)
    out_of_scope = await make_branch(db)
    eq_in = await make_equipment(db, in_scope)
    eq_out = await make_equipment(db, out_of_scope)
    user = await make_user(db)
    await add_finding(db, eq_in, FindingSeverity.CRITICAL)
    for _ in range(5):
        await add_finding(db, eq_out, FindingSeverity.CRITICAL)
    await db.commit()

    verdict = await build_verdict(
        db, Scope(level=ScopeLevel.BRANCH, branch_id=in_scope.id), [in_scope.id], user
    )

    # only the in-scope branch's single critical is counted, never the other branch's five
    assert verdict.kpis[0].value == "1"


# --- national sentence: mixed-band fleet -----------------------------------------------


@pytest.mark.asyncio
async def test_national_sentence_counts_needing_attention_and_critical(db):
    green = await make_branch(db)
    orange = await make_branch(db)
    red = await make_branch(db)
    user = await make_user(db)
    await make_critical_hvac(db, orange, 2)  # -> 79.0 (orange)
    await make_critical_hvac(db, red, 3)  # -> 68.5 (red)
    await db.commit()

    verdict = await build_verdict(
        db, Scope(level=ScopeLevel.NATIONAL), [green.id, orange.id, red.id], user
    )

    assert verdict.sentence == "2 סניפים דורשים טיפול, 1 מהם קריטיים."
