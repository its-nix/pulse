"""readings caggs real-time

Revision ID: 258313843ffc
Revises: 6fa6ab422cf5
Create Date: 2026-07-09 21:24:07.898862

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '258313843ffc'
down_revision: str | Sequence[str] | None = '6fa6ab422cf5'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema.

    Final-review fix (A): CAggs default `materialized_only=true`, so any row
    outside a CAgg's refresh-policy window (backfilled history older than the
    policy's start_offset) never materializes — and raw retention (14 days)
    then deletes it forever. Setting `materialized_only=false` makes the views
    read-through to raw `readings` for un-refreshed ranges, so charts always
    see real-time + historical data regardless of refresh-policy lag.

    TimescaleDB requires ALTER MATERIALIZED VIEW ... SET (...) on a
    continuous aggregate to run outside a transaction.
    """
    with op.get_context().autocommit_block():
        op.execute(
            "ALTER MATERIALIZED VIEW readings_hourly SET (timescaledb.materialized_only = false)"
        )
        op.execute(
            "ALTER MATERIALIZED VIEW readings_daily SET (timescaledb.materialized_only = false)"
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.get_context().autocommit_block():
        op.execute(
            "ALTER MATERIALIZED VIEW readings_hourly SET (timescaledb.materialized_only = true)"
        )
        op.execute(
            "ALTER MATERIALIZED VIEW readings_daily SET (timescaledb.materialized_only = true)"
        )
