"""users push_subscription

Revision ID: 9200af123cd5
Revises: e0ec37119d95
Create Date: 2026-07-10 17:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '9200af123cd5'
down_revision: str | Sequence[str] | None = 'e0ec37119d95'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'users',
        sa.Column('push_subscription', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('users', 'push_subscription')
    # No enum type introduced by this migration (a plain nullable JSONB
    # column) — nothing to .drop() here (project memory
    # alembic-enum-downgrade-pitfall only applies when sa.Enum(...) is used).
