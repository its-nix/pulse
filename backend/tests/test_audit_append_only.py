"""AuditLog append-only DB guard (Plan 9 Task 2b, spec §7.5).

Defense-in-depth beyond the app-level invariant (no code path ever
UPDATEs/DELETEs `audit_log`): a DB trigger that RAISES on UPDATE/DELETE, so
direct SQL tampering fails loudly. See migration
`b5e05cb2c761_audit_log_append_only_trigger`.
"""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.models.audit import AuditLog


@pytest.mark.asyncio
async def test_insert_and_select_still_work(db):
    db.add(AuditLog(actor="tester", action="probe", details={"k": "v"}))
    await db.commit()

    rows = (await db.execute(select(AuditLog).where(AuditLog.action == "probe"))).scalars().all()
    assert len(rows) == 1
    assert rows[0].actor == "tester"
    assert rows[0].details == {"k": "v"}


@pytest.mark.asyncio
async def test_direct_update_raises(db):
    db.add(AuditLog(actor="tester", action="probe", details={}))
    await db.commit()

    with pytest.raises(DBAPIError, match="append-only"):
        await db.execute(text("UPDATE audit_log SET action = 'hacked' WHERE action = 'probe'"))
        await db.commit()
    await db.rollback()

    # row is untouched
    row = (
        await db.execute(select(AuditLog).where(AuditLog.action == "probe"))
    ).scalar_one()
    assert row.action == "probe"


@pytest.mark.asyncio
async def test_direct_delete_raises(db):
    db.add(AuditLog(actor="tester", action="probe2", details={}))
    await db.commit()

    with pytest.raises(DBAPIError, match="append-only"):
        await db.execute(text("DELETE FROM audit_log WHERE action = 'probe2'"))
        await db.commit()
    await db.rollback()

    row = (
        await db.execute(select(AuditLog).where(AuditLog.action == "probe2"))
    ).scalar_one()
    assert row.action == "probe2"


@pytest.mark.asyncio
async def test_direct_truncate_raises(db):
    """Regression for the task-2 re-review HIGH finding
    (`.superpowers/sdd/task-2-rereview.md`): row-level `BEFORE UPDATE OR
    DELETE ... FOR EACH ROW` triggers (covered by the two tests above) do
    NOT fire for `TRUNCATE` — Postgres only fires a `TRUNCATE` on an
    explicitly-registered `FOR EACH STATEMENT` trigger for that event.
    Migration `b5e05cb2c761` now also installs
    `audit_log_no_truncate BEFORE TRUNCATE ... FOR EACH STATEMENT`, so a
    direct `TRUNCATE audit_log` (the exact bypass the compromised-credential
    threat model in the migration's docstring calls out — the app's `pdm`
    role owns the table, and an owner's row-level triggers don't block
    TRUNCATE) must now also raise.
    """
    db.add(AuditLog(actor="tester", action="probe3", details={}))
    await db.commit()

    with pytest.raises(DBAPIError, match="append-only"):
        await db.execute(text("TRUNCATE audit_log"))
        await db.commit()
    await db.rollback()

    # row survives the blocked TRUNCATE
    row = (
        await db.execute(select(AuditLog).where(AuditLog.action == "probe3"))
    ).scalar_one()
    assert row.action == "probe3"
