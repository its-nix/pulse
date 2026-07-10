"""Daily ScoreSnapshot writer (Plan 6 Task 2, deferred since P3).

Scheduled once/day from `app.main` (cron trigger, Asia/Jerusalem — see
`app.core.config.Settings.score_snapshot_hour`/`_minute`). Writes one
`ScoreSnapshot` row per branch for a given Israel calendar day, using the
same `branch_scores` engine the overview/branch-detail APIs already read
live (Plan 3 §9.1) — a snapshot is that engine's output frozen for the day,
not a separately-computed value.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.score_snapshot import ScoreSnapshot
from app.scoring.health import branch_scores


async def write_daily_snapshots(db: AsyncSession, *, today: date) -> int:
    """Insert a `ScoreSnapshot` for every branch that doesn't already have one
    for `today`. Idempotent: a branch with an existing `(branch_id, today)`
    row is skipped, so calling this twice the same day (a scheduler retry,
    a manual re-run) is a safe no-op for branches already written. Returns
    the number of rows inserted.
    """
    existing_stmt = select(ScoreSnapshot.branch_id).where(ScoreSnapshot.ts == today)
    already_snapshotted = set((await db.execute(existing_stmt)).scalars().all())

    scores = await branch_scores(db)
    inserted = 0
    for branch_id, branch_score in scores.items():
        if branch_id in already_snapshotted:
            continue
        db.add(
            ScoreSnapshot(
                branch_id=branch_id,
                score=branch_score.score,
                band=branch_score.band,
                ts=today,
            )
        )
        inserted += 1

    await db.commit()
    return inserted
