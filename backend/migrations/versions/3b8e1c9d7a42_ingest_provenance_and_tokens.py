"""ingest: monitoring_points.source/external_key + ingest_tokens (ingestion spec §5, §4.4)

Revision ID: 3b8e1c9d7a42
Revises: f1a2b3c4d5e6
Create Date: 2026-09-28 12:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '3b8e1c9d7a42'
down_revision: str | Sequence[str] | None = 'f1a2b3c4d5e6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema.

    * `monitoring_points.source` ('sim' | 'replay' | 'device'), NOT NULL with
      `server_default='sim'`, so every existing point becomes `sim` without a
      backfill. Plain string + CHECK, not a PG enum (project memory
      `alembic-enum-downgrade-pitfall`).
    * A trigger rejects any UPDATE that changes `source`: a point has exactly
      one kind of writer for life (spec §5). A real clamp replacing a simulated
      signal gets a NEW point instead.
    * `monitoring_points.external_key`, nullable + indexed: the branch-relative
      point key adapters address (`<equipment-key>/<parameter>`).
    * `ingest_tokens`: per-gateway bearer tokens (SHA-256 only), scoped to one
      branch and one source. No change to `readings`.
    """
    op.add_column(
        'monitoring_points',
        sa.Column('source', sa.String(length=8), server_default='sim', nullable=False),
    )
    op.create_check_constraint(
        'ck_monitoring_points_source',
        'monitoring_points',
        "source IN ('sim', 'replay', 'device')",
    )
    op.add_column(
        'monitoring_points', sa.Column('external_key', sa.String(length=64), nullable=True)
    )
    op.create_index(
        op.f('ix_monitoring_points_external_key'), 'monitoring_points', ['external_key']
    )
    op.execute(
        """
        CREATE FUNCTION monitoring_points_source_immutable() RETURNS trigger AS $$
        BEGIN
            IF NEW.source IS DISTINCT FROM OLD.source THEN
                RAISE EXCEPTION 'monitoring_points.source is immutable (point %: % -> %)',
                    OLD.id, OLD.source, NEW.source;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER monitoring_points_source_immutable
        BEFORE UPDATE ON monitoring_points
        FOR EACH ROW EXECUTE FUNCTION monitoring_points_source_immutable();
        """
    )

    op.create_table(
        'ingest_tokens',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('branch_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=64), nullable=False),
        sa.Column('source', sa.String(length=8), nullable=False),
        sa.Column('token_hash', sa.String(length=128), nullable=False),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_skew_s', sa.Float(), nullable=True),
        sa.CheckConstraint("source IN ('replay', 'device')", name='ck_ingest_tokens_source'),
        sa.ForeignKeyConstraint(['branch_id'], ['branches.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_ingest_tokens_branch_id'), 'ingest_tokens', ['branch_id'], unique=False
    )
    op.create_index(
        op.f('ix_ingest_tokens_token_hash'), 'ingest_tokens', ['token_hash'], unique=True
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_ingest_tokens_token_hash'), table_name='ingest_tokens')
    op.drop_index(op.f('ix_ingest_tokens_branch_id'), table_name='ingest_tokens')
    op.drop_table('ingest_tokens')
    op.execute(
        "DROP TRIGGER IF EXISTS monitoring_points_source_immutable ON monitoring_points;"
    )
    op.execute("DROP FUNCTION IF EXISTS monitoring_points_source_immutable();")
    op.drop_index(op.f('ix_monitoring_points_external_key'), table_name='monitoring_points')
    op.drop_column('monitoring_points', 'external_key')
    op.drop_constraint('ck_monitoring_points_source', 'monitoring_points', type_='check')
    op.drop_column('monitoring_points', 'source')
    # No enum introduced by this migration, nothing to `.drop()` on downgrade.
