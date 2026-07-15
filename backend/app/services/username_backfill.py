"""Backfill existing email-provisioned users' `username` to their email.

Shared by the `f1a2b3c4d5e6` Alembic migration and its test so both exercise
the EXACT same logic: the migration drives it via `op.get_bind()` (a sync
Connection facade — migrations run inside `AsyncConnection.run_sync`, see
`migrations/env.py`), the test drives it the same way via
`AsyncConnection.run_sync(backfill_email_usernames)`.

"Email-provisioned" is resolved through the durable audit trail the rest of
this codebase already uses for the one-email-one-account mapping
(`app.services.accounts`): a `signup_completed` or `oauth_login` `AuditLog`
row whose `details.user_id` points at the user carries that user's
`details.email`. Seeded demo users (`arik`, `dana.north`, ...) have NO such
row and are therefore left untouched.

Idempotent and collision-safe (Codex-review mandates):
- a user whose username already equals the email is skipped (no-op);
- a user whose email is already taken as a username by a DIFFERENT row is
  skipped — never crash the migration on the unique constraint;
- a corrupted/non-numeric `details.user_id` is skipped, not fatal.

This helper deliberately imports NOTHING from `app.models` (only SQLAlchemy
core) so it stays safe to import from an Alembic migration module.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection


def _normalize_email(email: str) -> str:
    """Mirror `app.models.approved_email.normalize_email` without importing it
    (keeps this helper model-dependency-free for the migration)."""
    return email.strip().lower()


def backfill_email_usernames(conn: Connection) -> int:
    """Set `username = <their email>` for every email-provisioned user whose
    username is not already the email. Returns the number of rows updated.

    `conn` is a synchronous SQLAlchemy `Connection` (what `op.get_bind()`
    hands a migration, and what `AsyncConnection.run_sync` passes its
    callable)."""
    audit_rows = conn.execute(
        text(
            "SELECT details->>'user_id' AS user_id, details->>'email' AS email "
            "FROM audit_log "
            "WHERE action IN ('signup_completed', 'oauth_login') "
            "AND details ? 'email' AND details ? 'user_id' "
            "ORDER BY id DESC"
        )
    ).fetchall()

    # Newest row per user wins (rows are ordered id DESC, first-seen kept), so
    # the latest recorded email is the one applied — matching how
    # `app.services.accounts.local_account_for_email` resolves the mapping.
    email_by_user: dict[int, str] = {}
    for raw_uid, raw_email in audit_rows:
        if raw_uid is None or raw_email is None:
            continue
        try:
            uid = int(raw_uid)
        except (TypeError, ValueError):
            # A corrupted/non-numeric user_id must never crash the migration.
            continue
        email = _normalize_email(raw_email)
        if email:
            email_by_user.setdefault(uid, email)

    updated = 0
    for uid, email in email_by_user.items():
        current = conn.execute(
            text("SELECT username FROM users WHERE id = :uid"), {"uid": uid}
        ).scalar_one_or_none()
        if current is None or current == email:
            # User gone, or already the email — idempotent no-op.
            continue
        taken = conn.execute(
            text("SELECT 1 FROM users WHERE username = :email AND id <> :uid"),
            {"email": email, "uid": uid},
        ).first()
        if taken is not None:
            # Username collision — skip rather than crash on the unique index.
            continue
        conn.execute(
            text("UPDATE users SET username = :email WHERE id = :uid"),
            {"email": email, "uid": uid},
        )
        updated += 1
    return updated
