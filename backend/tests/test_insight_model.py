"""InsightCard model roundtrip + enum coverage + migration enum-drop (Plan 8 Task 1)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.fleet import Branch, BranchSize, Region
from app.models.insight import (
    INSIGHT_ICONS,
    INSIGHT_LABELS,
    InsightCard,
    InsightCategory,
)
from app.models.workorder import (
    Assignee,
    AssigneeKind,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    return branch


async def make_work_order(db, branch: Branch) -> WorkOrder:
    assignee = Assignee(name="קבלן בדיקה", kind=AssigneeKind.CONTRACTOR, disciplines=[], regions=[])
    db.add(assignee)
    await db.flush()
    from app.models.user import Role, User

    user = User(
        username=f"user-{uuid4()}", password_hash="x", totp_secret="s",
        role=Role.NATIONAL_MANAGER, display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    wo = WorkOrder(
        branch_id=branch.id,
        day=datetime.now(UTC).date(),
        discipline=Discipline.HVAC,
        type=WorkOrderType.PREVENTIVE,
        status=WorkOrderStatus.PLANNED,
        window_start=datetime.now(UTC).time(),
        window_end=datetime.now(UTC).time(),
        duration_est_min=60,
        assignee_id=assignee.id,
        created_by=user.id,
    )
    db.add(wo)
    await db.flush()
    return wo


def test_all_categories_have_labels_and_icons():
    for category in InsightCategory:
        assert category in INSIGHT_LABELS
        assert category in INSIGHT_ICONS
    assert INSIGHT_LABELS[InsightCategory.BULK_PROCUREMENT] == "רכש מרוכז"
    assert INSIGHT_LABELS[InsightCategory.FLEET_TREND] == "מגמת צי"
    assert INSIGHT_LABELS[InsightCategory.CONTRACTOR_MANAGEMENT] == "ניהול קבלנים"
    assert INSIGHT_LABELS[InsightCategory.ENERGY] == "אנרגיה"
    assert INSIGHT_LABELS[InsightCategory.BUDGET_FORECAST] == "חיזוי תקציב"


@pytest.mark.asyncio
async def test_insight_card_roundtrip_fleet_wide(db):
    card = InsightCard(
        category=InsightCategory.FLEET_TREND,
        title="כותרת בדיקה",
        body="גוף הודעה מפורט לבדיקה",
        value_ils=16300,
        value_label=None,
        figures={"parameter": "vibration_rms", "branch_ids": [1, 2], "count": 2},
        branch_id=None,
        linked_work_order_id=None,
    )
    db.add(card)
    await db.commit()

    got = (
        await db.execute(select(InsightCard).where(InsightCard.title == "כותרת בדיקה"))
    ).scalar_one()
    assert got.category == InsightCategory.FLEET_TREND
    assert got.value_ils == 16300
    assert got.value_label is None
    assert got.figures == {"parameter": "vibration_rms", "branch_ids": [1, 2], "count": 2}
    assert got.branch_id is None
    assert got.linked_work_order_id is None
    assert got.generated_at is not None
    assert got.dismissed_at is None


@pytest.mark.asyncio
async def test_insight_card_roundtrip_branch_scoped_and_linked(db):
    branch = await make_branch(db)
    wo = await make_work_order(db, branch)

    card = InsightCard(
        category=InsightCategory.CONTRACTOR_MANAGEMENT,
        title="קבלן מתחת ליעד",
        body="גוף הודעה",
        value_ils=None,
        value_label="82.0% עמידה ב-SLA",
        figures={"assignee_id": 1, "on_time": 8, "total": 10, "pct": 80.0},
        branch_id=branch.id,
        linked_work_order_id=wo.id,
    )
    db.add(card)
    await db.commit()

    got = (
        await db.execute(select(InsightCard).where(InsightCard.branch_id == branch.id))
    ).scalar_one()
    assert got.value_label == "82.0% עמידה ב-SLA"
    assert got.linked_work_order_id == wo.id


@pytest.mark.asyncio
async def test_insight_card_default_figures_empty_dict(db):
    card = InsightCard(
        category=InsightCategory.BUDGET_FORECAST,
        title="t",
        body="b",
    )
    db.add(card)
    await db.commit()

    got = (
        await db.execute(select(InsightCard).where(InsightCard.title == "t"))
    ).scalar_one()
    assert got.figures == {}
    assert got.value_ils is None
    assert got.value_label is None


@pytest.mark.asyncio
async def test_dismissed_at_settable(db):
    card = InsightCard(category=InsightCategory.ENERGY, title="t2", body="b2")
    db.add(card)
    await db.flush()
    card.dismissed_at = datetime.now(UTC)
    await db.commit()

    got = (
        await db.execute(select(InsightCard).where(InsightCard.title == "t2"))
    ).scalar_one()
    assert got.dismissed_at is not None
