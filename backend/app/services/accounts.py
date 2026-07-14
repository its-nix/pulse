"""One-email-one-account helpers shared by BOTH account-creating paths
(Plan 12 Global Constraints, spec §6: "One email -> one account").

`User` has no `email` column (only `username`, whose value for a
JIT-provisioned/self-registered user is the email's local-part,
disambiguated on collision — not reliably reversible to an email). So
"does an account already exist for this email?" cannot be answered by a
`User` query. Instead, every account-creating path is REQUIRED to write an
`AuditLog` row carrying `details["email"]` (the normalized email):
`oauth_login` (Google JIT provisioning, `app.api.oauth.google_callback`)
and `signup_completed` (local self-registration,
`app.api.signup.signup_complete`). This module reads that audit-trail
mapping.

It lives in `app.services` — deliberately NOT inside either endpoint
module — so `app.api.signup` (which reuses `app.api.oauth`'s
`_unique_username`/cookie helper) and `app.api.oauth` (which needs the
reconciliation resolver) can both import it without a circular import.

Two questions are answered here:

- `email_has_account` — a boolean "is this email already claimed?" used by
  `/signup/request` (best-effort, don't-email-a-registered-address) and by
  `/signup/complete` (the authoritative creation-time 409 guard, run under
  the per-email advisory lock so a race between two flows for the same
  email resolves to exactly one winner).
- `local_account_for_email` — resolves the actual self-registered LOCAL
  `User` row for an email (via the `signup_completed` audit row's
  `details["user_id"]`), but ONLY when it is safe to link a Google identity
  onto it. Used by the Google path to reconcile onto an existing
  self-registered account instead of creating a duplicate. It returns
  `None` for a coincidental `username == email` LOCAL account that was NOT
  self-registered through the signup flow (no `signup_completed` row) —
  preserving Plan 11's account-takeover guard, which must never touch such
  an account.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.models.user import User


async def email_has_account(db: AsyncSession, email: str) -> bool:
    """True if EITHER account-creating path has already claimed `email`
    (an `oauth_login` or `signup_completed` audit row carries it). `email`
    must already be normalized (`normalize_email`)."""
    stmt = (
        select(AuditLog.id)
        .where(
            AuditLog.action.in_(("oauth_login", "signup_completed")),
            AuditLog.details["email"].astext == email,
        )
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def local_account_for_email(db: AsyncSession, email: str) -> User | None:
    """The self-registered LOCAL `User` for `email`, resolved via the
    `signup_completed` audit row's `details["user_id"]` — or `None` if there
    is no such row, the referenced user is gone, or it is not a *linkable*
    local account.

    "Linkable" means `auth_provider == 'local'` AND `google_sub is None`: a
    genuinely self-registered password account that has not yet been bound
    to a Google identity. This deliberately does NOT resolve a coincidental
    `username == email` local account that was created outside the signup
    flow (it has no `signup_completed` row), so the Google path keeps Plan
    11's takeover guard intact — such an account is never linked or touched.
    `email` must already be normalized.
    """
    user_id_text = (
        await db.execute(
            select(AuditLog.details["user_id"].astext)
            .where(
                AuditLog.action == "signup_completed",
                AuditLog.details["email"].astext == email,
            )
            .order_by(AuditLog.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if user_id_text is None:
        return None
    try:
        user_id = int(user_id_text)
    except (TypeError, ValueError):
        # A corrupted/imported audit row with a non-numeric user_id must not 500
        # the (unauthenticated) signup/reset endpoints — treat as "no account".
        return None

    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if user is None or user.auth_provider != "local" or user.google_sub is not None:
        return None
    return user
