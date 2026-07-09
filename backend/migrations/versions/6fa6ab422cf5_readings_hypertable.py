"""readings hypertable

Revision ID: 6fa6ab422cf5
Revises: a2e0658272d7
Create Date: 2026-07-09 20:07:28.264030

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '6fa6ab422cf5'
down_revision: str | Sequence[str] | None = 'a2e0658272d7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "readings",
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("point_id", sa.Integer(), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("quality", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("ts", "point_id"),
    )
    op.create_index("ix_readings_point_id", "readings", ["point_id"])
    op.execute("SELECT create_hypertable('readings', 'ts', chunk_time_interval => INTERVAL '1 day')")
    op.execute("ALTER TABLE readings SET (timescaledb.compress, timescaledb.compress_segmentby = 'point_id')")
    op.execute("SELECT add_compression_policy('readings', INTERVAL '3 days')")
    op.execute("SELECT add_retention_policy('readings', INTERVAL '14 days')")

    # TimescaleDB requires continuous-aggregate creation (and their policies) to run
    # outside a transaction. Alembic wraps migrations in a transaction by default,
    # so we drop into an autocommit block for these statements.
    with op.get_context().autocommit_block():
        op.execute("""
            CREATE MATERIALIZED VIEW readings_hourly
            WITH (timescaledb.continuous) AS
            SELECT time_bucket('1 hour', ts) AS bucket, point_id,
                   avg(value) AS avg_value, min(value) AS min_value,
                   max(value) AS max_value, count(*) AS n
            FROM readings GROUP BY bucket, point_id
            WITH NO DATA
        """)
        op.execute("""
            CREATE MATERIALIZED VIEW readings_daily
            WITH (timescaledb.continuous) AS
            SELECT time_bucket('1 day', ts) AS bucket, point_id,
                   avg(value) AS avg_value, min(value) AS min_value,
                   max(value) AS max_value, count(*) AS n
            FROM readings GROUP BY bucket, point_id
            WITH NO DATA
        """)
        op.execute("SELECT add_continuous_aggregate_policy('readings_hourly', start_offset => INTERVAL '3 days', end_offset => INTERVAL '1 hour', schedule_interval => INTERVAL '30 minutes')")
        op.execute("SELECT add_continuous_aggregate_policy('readings_daily', start_offset => INTERVAL '7 days', end_offset => INTERVAL '1 day', schedule_interval => INTERVAL '6 hours')")


def downgrade() -> None:
    """Downgrade schema."""
    with op.get_context().autocommit_block():
        op.execute("DROP MATERIALIZED VIEW IF EXISTS readings_daily")
        op.execute("DROP MATERIALIZED VIEW IF EXISTS readings_hourly")
    op.drop_table("readings")
