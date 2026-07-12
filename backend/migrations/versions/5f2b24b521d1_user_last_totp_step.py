"""user last totp step

Plan 9 Task 2c (spec §7.3): TOTP replay guard. Nullable, additive — the last
TOTP timestep (Unix time // 30s) this user has successfully consumed
(`app.services.auth.login`); `NULL` for a user who has never logged in.
Together with `app.core.security.totp_step_for`, a code is rejected if its
matched step is <= this value, even though it's still within the ±1-step
clock-skew window pyotp would otherwise accept — so a valid code can't be
replayed.

Revision ID: 5f2b24b521d1
Revises: b5e05cb2c761
Create Date: 2026-07-12 01:09:16.203225

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '5f2b24b521d1'
down_revision: str | Sequence[str] | None = 'b5e05cb2c761'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('users', sa.Column('last_totp_step', sa.Integer(), nullable=True))
    # NOT applied: autogenerate also proposed dropping `readings_ts_idx` (a
    # TimescaleDB-internal index created automatically by `create_hypertable`,
    # not declared anywhere in app.models.reading or any prior migration) —
    # the same pre-existing autogenerate false-positive discarded by every
    # prior migration that ran into it (see e.g. 9bbb23010fba, fe96949485cf).


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('users', 'last_totp_step')
