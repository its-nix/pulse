"""oauth_states (Plan 11 Task 3)

Revision ID: 71211bec01a6
Revises: 77ee2059aa24
Create Date: 2026-07-14 01:53:11.110207

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '71211bec01a6'
down_revision: str | Sequence[str] | None = '77ee2059aa24'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema.

    Hand-edited from the raw `alembic revision --autogenerate` output (this
    repo's established pattern, see e.g. `77ee2059aa24`): the raw diff also
    proposed dropping/recreating `readings_ts_idx` (a hypertable index
    Timescale manages, not this ORM) and swapping `ix_users_google_sub` for
    an unnamed unique constraint — both pre-existing autogenerate false
    positives unrelated to this migration's actual change (adding
    `oauth_states`), so both are omitted here.
    """
    op.create_table(
        'oauth_states',
        sa.Column('state', sa.String(length=128), nullable=False),
        sa.Column('nonce', sa.String(length=128), nullable=False),
        sa.Column('code_verifier', sa.String(length=128), nullable=False),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint('state'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('oauth_states')
    # No enum introduced by this migration, nothing to `.drop()` on downgrade
    # (project memory `alembic-enum-downgrade-pitfall` doesn't apply here).
