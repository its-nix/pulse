"""password reset: purpose column + password_reset_sessions (Plan 12 reset)

Revision ID: c7f4a2b9d1e3
Revises: e4e93b698bb1
Create Date: 2026-07-14 21:15:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c7f4a2b9d1e3'
down_revision: str | Sequence[str] | None = 'e4e93b698bb1'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema.

    Grows the existing `email_verification_codes` table to serve BOTH the
    signup and the password-reset flow: a `purpose` column
    (`'signup'`|`'reset'`, plain `String` — not a PG enum, following this
    project's small-closed-value-set convention so an Alembic downgrade has
    no enum type to `.drop()`, project memory `alembic-enum-downgrade-pitfall`)
    scopes every query to its own flow. Its `server_default='signup'` keeps
    every pre-existing row (all signup codes) correct without a backfill.

    Adds `password_reset_sessions` — the reset flow's analogue of
    `signup_sessions`: a unique `token_hash` (mirroring
    `auth_sessions.token_hash`) bridging a verified reset code to the final
    password change, bound to the `user_id` resolved at verify time (FK to
    `users`, cascade-deleted with the user). No PG enum introduced.
    """
    op.add_column(
        'email_verification_codes',
        sa.Column(
            'purpose', sa.String(length=16), server_default='signup', nullable=False
        ),
    )
    op.create_table(
        'password_reset_sessions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('token_hash', sa.String(length=128), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_password_reset_sessions_token_hash'), 'password_reset_sessions',
        ['token_hash'], unique=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        op.f('ix_password_reset_sessions_token_hash'),
        table_name='password_reset_sessions',
    )
    op.drop_table('password_reset_sessions')
    op.drop_column('email_verification_codes', 'purpose')
    # No enum introduced by this migration, nothing to `.drop()` on downgrade
    # (project memory `alembic-enum-downgrade-pitfall` doesn't apply here).
