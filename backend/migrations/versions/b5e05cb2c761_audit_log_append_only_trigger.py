"""audit log append only trigger

Plan 9 Task 2b (spec §7.5): defense-in-depth beyond the app-level invariant
that no code path ever UPDATEs, DELETEs, or TRUNCATEs `audit_log` rows (see
`app.models.audit`'s module docstring) — triggers that RAISE so any direct
SQL tampering (a bad manual query, a future bug, a compromised DB
credential) fails loudly instead of silently. A `CREATE RULE ... DO INSTEAD
NOTHING` was deliberately NOT used: rules silently no-op the statement
(UPDATE/DELETE would appear to "succeed" with 0 rows affected, masking the
tamper attempt); a trigger that raises makes it unmissable. INSERT and
SELECT are untouched.

Two triggers, not one, because Postgres never fires a `FOR EACH ROW`
trigger for `TRUNCATE` (it doesn't iterate rows) — only a `FOR EACH
STATEMENT` trigger explicitly registered `BEFORE TRUNCATE` catches it. Both
share the same `audit_log_append_only()` function (it never touches
NEW/OLD, so it's valid for both a row-level and a statement-level trigger).
Amended in place (task-2 re-review HIGH finding, `.superpowers/sdd/
task-2-rereview.md`) rather than added as a follow-up migration: at the
time of the fix this revision was committed but not yet deployed anywhere
(VPS still on an earlier migration), so folding both append-only guards
into one coherent migration is cleaner than two.

Residual risk, documented honestly rather than implied fully closed: the
app connects to Postgres as `pdm`, the table's OWNER. An owner can always
`ALTER TABLE audit_log DISABLE TRIGGER ALL;` before tampering — no trigger
can stop that. Closing that gap needs a separate non-owner app role with
only INSERT/SELECT on `audit_log` (larger change, out of this task's
scope, tracked as follow-up). This migration raises the bar against the
common cases (accidental UPDATE/DELETE/TRUNCATE, a naive compromised-
credential script that doesn't think to disable triggers first) without
claiming to fully close the same-role-compromise threat model.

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
    op.execute(
        """
        CREATE TRIGGER audit_log_no_truncate
        BEFORE TRUNCATE ON audit_log
        FOR EACH STATEMENT EXECUTE FUNCTION audit_log_append_only();
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TRIGGER IF EXISTS audit_log_no_truncate ON audit_log;")
    op.execute("DROP TRIGGER IF EXISTS audit_log_no_update_delete ON audit_log;")
    op.execute("DROP FUNCTION IF EXISTS audit_log_append_only();")
