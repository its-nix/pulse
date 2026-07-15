"""email is the login username: backfill provisioned usernames to email

Revision ID: f1a2b3c4d5e6
Revises: c7f4a2b9d1e3
Create Date: 2026-07-15 09:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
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
    # Widen `users.username` from String(64) to String(256) BEFORE any
    # backfill write. "Email IS the username" now stores `normalize_email`
    # here, and an allowlisted email can be up to 256 chars (matching
    # `approved_emails.email`, whose `_EMAIL_RE` has no length cap), so a
    # 65+ char email — even one only present in an audit row this backfill
    # replays — would otherwise `StringDataRightTruncation` on the UPDATE.
    op.alter_column(
        "users", "username", existing_type=sa.String(64), type_=sa.String(256)
    )
    # The same "email IS the username" provisioning path also stamps the email
    # into `users.display_name` (was String(128), set `display_name=email`) and
    # — via the `signup_completed` audit row's `actor=username` — into
    # `audit_log.actor` (was String(64), previously the ≤64-char local-part).
    # Widen both so a long allowlisted email can't `StringDataRightTruncation`
    # 500 on `/signup/complete` or a Google login.
    op.alter_column(
        "users", "display_name", existing_type=sa.String(128), type_=sa.String(256)
    )
    op.alter_column(
        "audit_log", "actor", existing_type=sa.String(64), type_=sa.String(256)
    )
    backfill_email_usernames(op.get_bind())


def downgrade() -> None:
    """No-op — intentionally irreversible.

    The pre-migration usernames (email local-parts, some `-N`-disambiguated)
    are not reliably reconstructable from the email alone, and some accounts
    (e.g. user id=9) were already the email before this migration ran.
    Reversing would risk clobbering usernames that were legitimately the
    email, so downgrade does nothing.

    The `username` column is deliberately LEFT at String(256) too: after the
    backfill above, any full-email username longer than 64 chars would make a
    narrowing `alter_column` back to String(64) fail with
    `StringDataRightTruncation`. The wider column is harmless to a downgraded
    schema (it only permits longer values), so the width is treated as a
    one-way widening — best-effort/no-op on the way down, matching the
    irreversible backfill."""
    pass
