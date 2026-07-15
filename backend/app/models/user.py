"""User, roles, and auth sessions."""

import enum
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Role(enum.StrEnum):
    NATIONAL_MANAGER = "national_manager"
    REGIONAL_MANAGER = "regional_manager"
    TECHNICIAN = "technician"
    EXECUTIVE = "executive"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # `String(256)` to match `approved_email.email` (allowlisted emails can be
    # up to 256 chars, `_EMAIL_RE` has no length cap): as of "email IS the
    # username", provisioning writes `normalize_email(email)` here, so a
    # narrower column would truncate/500 a long email on signup/OAuth. Widened
    # for existing DBs by migration `f1a2b3c4d5e6` before its backfill.
    username: Mapped[str] = mapped_column(String(256), unique=True, index=True)
    # Nullable as of Plan 11 Task 1 (Google OAuth): a `auth_provider='google'`
    # JIT-provisioned user (Task 3) has neither — Google SSO satisfies 2FA on
    # its own (Plan 11 Global Constraints), so there is no app TOTP secret,
    # and there is no local password at all. `auth_provider='local'` accounts
    # (the existing/only path through v0.1) keep both set and keep mandatory
    # TOTP unchanged — that path is not weakened by this change.
    password_hash: Mapped[str | None] = mapped_column(String(256), default=None)
    totp_secret: Mapped[str | None] = mapped_column(String(64), default=None)
    # 'local' | 'google'. Plain `str` (not a PG `Enum`) — this project's
    # documented convention for small, closed, code-validated value sets
    # (see `app.models.notification` module docstring, project memory
    # `alembic-enum-downgrade-pitfall`): one fewer enum type an Alembic
    # downgrade must explicitly `.drop()`.
    auth_provider: Mapped[str] = mapped_column(String(16), server_default="local")
    # Google's stable per-account subject id (`sub` claim). Unique + nullable:
    # only `auth_provider='google'` users ever have one; Task 3 looks up an
    # existing Google user by this column first (falling back to email, then
    # JIT-creating) so a re-login never creates a duplicate user.
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True, default=None)
    role: Mapped[Role] = mapped_column(Enum(Role, values_callable=lambda e: [m.value for m in e]))
    region: Mapped[str | None] = mapped_column(String(32), default=None)
    display_name: Mapped[str] = mapped_column(String(256))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # TOTP replay guard (Plan 9 Task 2c, spec §7.3): the last TOTP timestep
    # (Unix time // 30s) successfully consumed by this user. A ±1-step clock
    # skew window is still honored on verify (`app.core.security
    # .totp_step_for`), but a step, once used, can never be reused — see
    # `app.services.auth.login`.
    last_totp_step: Mapped[int | None] = mapped_column(Integer, default=None)
    # Web Push subscription (Plan 5 Task 7, spec §4.4): the browser
    # `PushSubscription.toJSON()` shape, i.e. `{"endpoint": ..., "keys":
    # {"p256dh": ..., "auth": ...}}` — stored verbatim, validated minimally
    # by `app.api.push`'s request model. Nullable: most users never opt in.
    # Cleared (set back to None) by `app.notify.transport.send_web_push` on
    # a 404/410 "gone" response from the push service.
    push_subscription: Mapped[dict[str, Any] | None] = mapped_column(JSONB, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
