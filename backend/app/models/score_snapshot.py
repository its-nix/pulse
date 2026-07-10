"""Daily branch health-score snapshots (Plan 6 Task 2; §9.1 score-over-time).

Written once/day by `app.scoring.snapshot.write_daily_snapshots`, scheduled
from `app.main` on a cron trigger (Asia/Jerusalem). `(branch_id, ts)` is
unique — a rerun for a day that already has a row is a no-op; the writer
itself also skips branches that already have today's row (belt-and-braces:
the writer's skip is the primary idempotency mechanism, this unique index is
the safety net against a race or a bug in that skip logic).
"""

from datetime import date

from sqlalchemy import Date, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class ScoreSnapshot(Base):
    __tablename__ = "score_snapshots"
    __table_args__ = (Index("uq_score_snapshots_branch_ts", "branch_id", "ts", unique=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    branch_id: Mapped[int] = mapped_column(
        ForeignKey("branches.id", ondelete="CASCADE"), index=True
    )
    score: Mapped[float] = mapped_column(Float)
    band: Mapped[str] = mapped_column(String(8))
    ts: Mapped[date] = mapped_column(Date, index=True)
