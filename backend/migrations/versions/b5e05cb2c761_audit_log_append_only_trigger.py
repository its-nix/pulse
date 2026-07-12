"""audit log append only trigger

Plan 9 Task 2b (spec §7.5): defense-in-depth beyond the app-level invariant
that no code path ever UPDATEs or DELETEs `audit_log` rows (see
`app.models.audit`'s module docstring) — a BEFORE UPDATE/DELETE trigger that
RAISES so any direct SQL tampering (a bad manual query, a future bug, a
compromised DB credential) fails loudly instead of silently. A `CREATE RULE
... DO INSTEAD NOTHING` was deliberately NOT used: rules silently no-op the
statement (UPDATE/DELETE would appear to "succeed" with 0 rows affected,
masking the tamper attempt); a trigger that raises makes it unmissable.
INSERT and SELECT are untouched.

Revision ID: b5e05cb2c761
Revises: 4232967fc510
Create Date: 2026-07-12 01:08:13.418818

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b5e05cb2c761'
down_revision: str | Sequence[str] | None = '4232967fc510'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        """
        CREATE FUNCTION audit_log_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_log is append-only: % not permitted', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_log_no_update_delete
        BEFORE UPDATE OR DELETE ON audit_log
        FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TRIGGER IF EXISTS audit_log_no_update_delete ON audit_log;")
    op.execute("DROP FUNCTION IF EXISTS audit_log_append_only();")
