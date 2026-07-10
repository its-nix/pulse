"""alert closed_reason

Revision ID: 379bc63dc8a3
Revises: 9200af123cd5
Create Date: 2026-07-11 00:15:34.889752

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '379bc63dc8a3'
down_revision: str | Sequence[str] | None = '9200af123cd5'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Plain nullable str column (no PG enum — matches app.models.notification's
    # documented convention; see app.models.alert.Alert docstring).
    op.add_column('alerts', sa.Column('closed_reason', sa.String(length=16), nullable=True))

    # Backfill existing CLOSED rows using the same signature
    # `app.engine.alerts._revive_born_closed_sibling` used before this
    # migration to identify a "born-closed dedup artifact": a CLOSED alert
    # whose own Finding is still OPEN. Everything else that is CLOSED closed
    # via the ordinary hysteresis/auto-close path.
    op.execute(
        """
        UPDATE alerts a
        SET closed_reason = 'dedup'
        FROM findings f
        WHERE a.finding_id = f.id
          AND a.status = 'closed'
          AND f.closed_at IS NULL
        """
    )
    op.execute(
        """
        UPDATE alerts a
        SET closed_reason = 'auto'
        WHERE a.status = 'closed'
          AND a.closed_reason IS NULL
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    # No enum type introduced by this migration (a plain nullable
    # String(16) column) — nothing to .drop() here (project memory
    # alembic-enum-downgrade-pitfall only applies when sa.Enum(...) is used).
    op.drop_column('alerts', 'closed_reason')
