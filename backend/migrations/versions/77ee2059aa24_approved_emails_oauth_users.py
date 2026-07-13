"""approved_emails + users OAuth columns (Plan 11 Task 1)

Revision ID: 77ee2059aa24
Revises: 5f2b24b521d1
Create Date: 2026-07-14 00:58:58.884452

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '77ee2059aa24'
down_revision: str | Sequence[str] | None = '5f2b24b521d1'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'approved_emails',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=256), nullable=False),
        # Reuses the existing `role` PG enum type created by
        # 1ed6390ef475 (users.role) — create_type=False so this migration
        # does NOT try to CREATE TYPE role again, and (per project memory
        # alembic-enum-downgrade-pitfall) this migration's own downgrade
        # must NOT drop it either: `users.role` still depends on it.
        sa.Column(
            'role',
            postgresql.ENUM(
                'national_manager', 'regional_manager', 'technician', 'executive',
                name='role', create_type=False,
            ),
            nullable=False,
        ),
        sa.Column('region', sa.String(length=32), nullable=True),
        sa.Column('added_by', sa.Integer(), nullable=True),
        sa.Column(
            'added_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False,
        ),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['added_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_approved_emails_email'), 'approved_emails', ['email'], unique=True,
    )

    op.add_column(
        'users',
        sa.Column('auth_provider', sa.String(length=16), server_default='local', nullable=False),
    )
    op.add_column('users', sa.Column('google_sub', sa.String(length=255), nullable=True))
    op.create_index(
        op.f('ix_users_google_sub'), 'users', ['google_sub'], unique=True,
    )
    op.alter_column('users', 'password_hash', existing_type=sa.String(length=256), nullable=True)
    op.alter_column('users', 'totp_secret', existing_type=sa.String(length=64), nullable=True)


def downgrade() -> None:
    """Downgrade schema.

    Restoring NOT NULL on `password_hash`/`totp_secret` is only safe if no
    row has a NULL in either column at downgrade time — i.e. no
    `auth_provider='google'` (or any other NULL-password) user exists yet.
    That is true for every environment this migration will actually be
    downgraded in during this plan (Task 1 ships before Task 2/3 wire up any
    code path that could create such a user), so the ALTER below is left as
    a hard NOT NULL restore rather than silently leaving the columns
    nullable — the honest, pragmatic choice per the migration brief. If this
    is ever downgraded on a database that already has live Google users, the
    ALTER will fail with a NOT NULL violation; the fix is to either delete/
    backfill those rows first, or accept nullable columns on downgrade (this
    is a deliberate choice, not an oversight).
    """
    op.alter_column('users', 'totp_secret', existing_type=sa.String(length=64), nullable=False)
    op.alter_column('users', 'password_hash', existing_type=sa.String(length=256), nullable=False)
    op.drop_index(op.f('ix_users_google_sub'), table_name='users')
    op.drop_column('users', 'google_sub')
    op.drop_column('users', 'auth_provider')

    op.drop_index(op.f('ix_approved_emails_email'), table_name='approved_emails')
    op.drop_table('approved_emails')
    # No enum .drop() here: `role` is reused from 1ed6390ef475 (users.role),
    # which still owns it and still needs it after this downgrade — dropping
    # it here would break the `users` table this migration doesn't touch.
