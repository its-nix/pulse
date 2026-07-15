"""email is the login username: backfill provisioned usernames to email

Revision ID: f1a2b3c4d5e6
Revises: c7f4a2b9d1e3
Create Date: 2026-07-15 09:30:00.000000

"""
from collections.abc import Sequence

from alembic import op

from app.services.username_backfill import backfill_email_usernames

# revision identifiers, used by Alembic.
revision: str = 'f1a2b3c4d5e6'
down_revision: str | Sequence[str] | None = 'c7f4a2b9d1e3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Data migration only (no schema change): repoint every existing
    email-provisioned user's `username` to their full email.

    Before this change, `app.api.signup`'s `/complete` and `app.api.oauth`'s
    JIT provisioning derived a user's `username` from the email's local-part
    (`lior3226@gmail.com` -> `lior3226`), disambiguated on collision. Those
    accounts are now identified by email, so their stored `username` must
    become the email. The email is sourced from the durable audit trail
    (`signup_completed`/`oauth_login` rows carrying `details.user_id` +
    `details.email`) — the same one-email-one-account mapping
    `app.services.accounts` already relies on. Seeded demo users (`arik`,
    `dana.north`, ...) have no such audit row and are left untouched.

    The whole thing is IDEMPOTENT and collision-safe (see
    `backfill_email_usernames`): user id=9 (`lior3226@gmail.com`) was already
    hand-migrated to its email and is a no-op here; any username collision is
    skipped rather than crashing on the unique index. Introduces no PG enum,
    so nothing extra to `.drop()` on downgrade (project memory
    `alembic-enum-downgrade-pitfall` does not apply)."""
    backfill_email_usernames(op.get_bind())


def downgrade() -> None:
    """No-op — intentionally irreversible.

    The pre-migration usernames (email local-parts, some `-N`-disambiguated)
    are not reliably reconstructable from the email alone, and some accounts
    (e.g. user id=9) were already the email before this migration ran.
    Reversing would risk clobbering usernames that were legitimately the
    email, so downgrade does nothing."""
    pass
