"""Google-OAuth allowlist (Plan 11 Task 1, spec Track B).

`ApprovedEmail` is *authorization*, not authentication: Google only proves
the user controls the email address (Task 2/3's `email_verified` check); the
allowlist entry is the sole source of the JIT-provisioned user's `role` and
`region` — never inferred from the Google profile (Plan 11 Global
Constraints). `role` reuses the existing `role` PG enum type verbatim
(`app.models.user.Role`, `create_type=False` — see below); `region` is a
plain nullable `str` holding an `app.models.fleet.Region` `.value`, mirroring
`User.region`'s own column (not a PG enum there either) so a JIT-provisioned
user's `region` copies straight across with no type conversion. No new enum
type is introduced by this module, so this migration has nothing extra to
`.drop()` on downgrade (project memory `alembic-enum-downgrade-pitfall`
doesn't apply).

`email` is always stored lowercased+stripped (see `normalize_email`) and is
unique+indexed; case-insensitive lookup is a caller convenience
(`find_active`), not a DB-level `citext`/functional index, to keep the
migration simple — every write path in this codebase (Task 3's JIT
provisioning, Task 4's admin API) is expected to go through
`normalize_email`/`find_active` rather than raw `ApprovedEmail.email ==`
comparisons.

"Active" (`revoked_at IS NULL`) is exposed as a plain instance property —
unlike `MuteRule`'s "active" (a point-in-time window over `starts_at`/
`ends_at`, computed by `app.notify.engine.active_mute` because it depends on
"now"), this one is a static fact about the row itself, so a property reads
more naturally than a query helper.

`added_by` is nullable: Task 4's admin API always sets it (the acting
national manager), but the optional `OAUTH_SEED_EMAILS` startup hook
(`app.seed.seed_approved_emails`) provisions entries with no acting admin —
`SET NULL` on the referenced user's deletion rather than cascading the
allowlist entry away with them.
"""

from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.user import Role


def normalize_email(email: str) -> str:
    """The canonical lowercased+stripped form every `ApprovedEmail.email`
    write and lookup must use (Plan 11 Global Constraints: "Email compared
    case-insensitively (store lowercased)")."""
    return email.strip().lower()


class ApprovedEmail(Base):
    __tablename__ = "approved_emails"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(256), unique=True, index=True)
    role: Mapped[Role] = mapped_column(
        Enum(Role, name="role", values_callable=lambda e: [m.value for m in e], create_type=False)
    )
    region: Mapped[str | None] = mapped_column(String(32), default=None)
    added_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    @property
    def active(self) -> bool:
        return self.revoked_at is None


async def find_active(db: AsyncSession, email: str) -> ApprovedEmail | None:
    """Case-insensitive lookup of an active (non-revoked) allowlist entry —
    Task 3's JIT-provisioning contract: `email` may be any case, matched
    against the stored lowercased form via `normalize_email`."""
    stmt = select(ApprovedEmail).where(
        ApprovedEmail.email == normalize_email(email),
        ApprovedEmail.revoked_at.is_(None),
    )
    return (await db.execute(stmt)).scalar_one_or_none()
