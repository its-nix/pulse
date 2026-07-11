"""InsightCard: AI-insights screen model (Plan 8 Task 1, PRD §7).

`InsightCard` rows are DERIVED, not authored: `app.insights.generate.regenerate`
re-runs a set of grounded queries over the fleet's current findings/work
orders and replaces the *regenerable* card set (see that module's docstring
for the exact idempotency rule). Every card's `figures` JSONB carries the
inputs (branch ids, counts, per-unit ₪ constants) that reproduce `value_ils`
— PRD "insights are grounded, not faked" — so a viewer (or a test) can always
recompute the number from `figures` alone.

`category` is a real PG `Enum` (not a plain `str`, unlike
`app.models.notification`'s documented convention) because the value set is
small, closed, and driven entirely by this module — same tradeoff Alert/
Finding already make (project memory `alembic-enum-downgrade-pitfall`: the
downgrade must `.drop()` it explicitly, which this migration does).

`branch_id` nullable = fleet-wide card (e.g. `budget_forecast` sums across
every branch); a category-specific card that names one branch scopes to it.

`linked_work_order_id` is a plain nullable FK — deliberately NOT unique.
Task 2's convert-to-action sets it once a card is turned into a WorkOrder
(the "bidirectional link" PRD §7 calls for; the WorkOrder side of that link
lives in that order's own `details`, not here). One insight links to at most
one WorkOrder (convert is a single action), but nothing here stops a second,
independently-derived card from *also* naming the same WorkOrder id in some
future feature — a uniqueness constraint would encode a stronger invariant
than "this card was converted", so it's left off.

`dismissed_at` is the other terminal state ("התעלם", Task 2). Both
`linked_work_order_id IS NOT NULL` and `dismissed_at IS NOT NULL` cards are
excluded from `regenerate`'s replace set — they've left the "auto-derived"
lifecycle and become durable user decisions.
"""

import enum
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _enum_values(e: type[enum.Enum]) -> list[str]:
    return [m.value for m in e]


class InsightCategory(enum.StrEnum):
    BULK_PROCUREMENT = "bulk_procurement"
    FLEET_TREND = "fleet_trend"
    CONTRACTOR_MANAGEMENT = "contractor_management"
    ENERGY = "energy"
    BUDGET_FORECAST = "budget_forecast"


INSIGHT_LABELS: dict[InsightCategory, str] = {
    InsightCategory.BULK_PROCUREMENT: "רכש מרוכז",
    InsightCategory.FLEET_TREND: "מגמת צי",
    InsightCategory.CONTRACTOR_MANAGEMENT: "ניהול קבלנים",
    InsightCategory.ENERGY: "אנרגיה",
    InsightCategory.BUDGET_FORECAST: "חיזוי תקציב",
}

# Icon keys the frontend maps to a concrete icon component (Task 4) — plain
# strings, not asset paths, so this backend module carries zero UI concerns.
INSIGHT_ICONS: dict[InsightCategory, str] = {
    InsightCategory.BULK_PROCUREMENT: "cart",
    InsightCategory.FLEET_TREND: "trend",
    InsightCategory.CONTRACTOR_MANAGEMENT: "contractor",
    InsightCategory.ENERGY: "energy",
    InsightCategory.BUDGET_FORECAST: "budget",
}


class InsightCard(Base):
    __tablename__ = "insight_cards"
    __table_args__ = (
        # "Active cards" (not dismissed) is the API's/weekly-summary's
        # dominant read pattern (Task 2) — mirrors app.models.finding's
        # ix_findings_open partial-index convention.
        Index(
            "ix_insight_cards_active",
            "generated_at",
            postgresql_where=text("dismissed_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category: Mapped[InsightCategory] = mapped_column(
        Enum(InsightCategory, name="insight_category", values_callable=_enum_values),
        index=True,
    )
    title: Mapped[str] = mapped_column(String(256))
    body: Mapped[str] = mapped_column(Text)
    value_ils: Mapped[int | None] = mapped_column(Integer, default=None)
    value_label: Mapped[str | None] = mapped_column(String(64), default=None)
    figures: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    branch_id: Mapped[int | None] = mapped_column(
        ForeignKey("branches.id", ondelete="CASCADE"), index=True, default=None
    )
    linked_work_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("work_orders.id", ondelete="CASCADE"), default=None
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
