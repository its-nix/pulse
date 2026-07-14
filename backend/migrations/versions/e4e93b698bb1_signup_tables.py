"""signup tables (Plan 12 Task 1)

Revision ID: e4e93b698bb1
Revises: 71211bec01a6
Create Date: 2026-07-14 19:59:39.372281

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'e4e93b698bb1'
down_revision: str | Sequence[str] | None = '71211bec01a6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema.

    Two tables for the self-service allowlisted-registration flow
    (`app.models.signup`): `email_verification_codes` (index on `email` —
    Task 2's `/verify` looks up the latest active code per email) and
    `signup_sessions` (unique index on `token_hash`, mirroring
    `auth_sessions.token_hash` — the bridge between a verified email and
    the final account-creation step). Neither introduces a PG enum, so
    there is nothing extra to `.drop()` on downgrade (project memory
    `alembic-enum-downgrade-pitfall` doesn't apply here).
    """
    op.create_table(
        'email_verification_codes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=256), nullable=False),
        sa.Column('code_hash', sa.String(length=64), nullable=False),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
        sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_email_verification_codes_email'), 'email_verification_codes', ['email'],
        unique=False,
    )
    op.create_table(
        'signup_sessions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('token_hash', sa.String(length=128), nullable=False),
        sa.Column('email', sa.String(length=256), nullable=False),
        sa.Column('pending_totp_secret', sa.String(length=64), nullable=False),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('totp_attempts', sa.Integer(), server_default='0', nullable=False),
        sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_signup_sessions_email'), 'signup_sessions', ['email'], unique=False,
    )
    op.create_index(
        op.f('ix_signup_sessions_token_hash'), 'signup_sessions', ['token_hash'], unique=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_signup_sessions_token_hash'), table_name='signup_sessions')
    op.drop_index(op.f('ix_signup_sessions_email'), table_name='signup_sessions')
    op.drop_table('signup_sessions')
    op.drop_index(
        op.f('ix_email_verification_codes_email'), table_name='email_verification_codes'
    )
    op.drop_table('email_verification_codes')
    # No enum introduced by this migration, nothing to `.drop()` on downgrade
    # (project memory `alembic-enum-downgrade-pitfall` doesn't apply here).
