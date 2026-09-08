"""Audit-log read API tests (ICP review 2026-09-08).

Covers the RBAC gate on every route (national-manager only — the log is
fleet-wide and deliberately not region-scoped, so a regional manager or
technician reaching it would be a scope leak), newest-first paging with an
honest total, the action/actor filters, and the CSV export's contract: the
UTF-8 BOM that keeps Hebrew readable in Excel, the attachment filename, and
the fact that the export honours the same filters as the list.
"""

from __future__ import annotations

import pytest

from app.models.audit import AuditLog
from app.models.user import Role
from tests.helpers import login_as

LIST = "/api/audit"
ACTIONS = "/api/audit/actions"
EXPORT = "/api/audit/export.csv"


async def _seed(db, rows: list[tuple[str | None, str, str | None, dict]]) -> None:
    for actor, action, entity, details in rows:
        db.add(AuditLog(actor=actor, action=action, entity=entity, details=details))
    await db.commit()


@pytest.mark.asyncio
async def test_non_national_403_on_every_route(client, db):
    await _seed(db, [("arik", "threshold.update", "vibration_rms", {"to": 7.1})])

    for role, region in (
        (Role.REGIONAL_MANAGER, "צפון"),
        (Role.TECHNICIAN, "צפון"),
        (Role.EXECUTIVE, None),
    ):
        await login_as(client, db, role, region=region, username=f"u-{role.value}")
        assert (await client.get(LIST)).status_code == 403
        assert (await client.get(ACTIONS)).status_code == 403
        assert (await client.get(EXPORT)).status_code == 403


@pytest.mark.asyncio
async def test_unauthenticated_401(client):
    assert (await client.get(LIST)).status_code == 401


@pytest.mark.asyncio
async def test_returns_newest_first_with_total(client, db):
    # Log in FIRST: `login_as` itself writes a `login_success` audit row (the
    # log really does capture auth events), so seeding afterwards is the only
    # way to know the seeded rows are the newest ones.
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    await _seed(
        db,
        [
            ("arik", "threshold.update", "a", {"n": 1}),
            ("arik", "alert.mute", "b", {"n": 2}),
            (None, "alert.auto_close", "c", {"n": 3}),
        ],
    )

    body = (await client.get(LIST)).json()

    # 3 seeded + the login row this test's own sign-in produced.
    assert body["total"] == 4
    assert [e["details"].get("n") for e in body["entries"][:3]] == [3, 2, 1]
    # A system-originated row keeps a null actor rather than being blanked to
    # an empty string — "the system did this" is itself an audit answer.
    assert body["entries"][0]["actor"] is None


@pytest.mark.asyncio
async def test_paging_reports_full_total_not_page_size(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    await _seed(db, [("arik", "threshold.update", None, {"n": i}) for i in range(5)])

    # Filtered to the seeded action so the sign-in row does not perturb the
    # arithmetic this test is actually about.
    body = (await client.get(f"{LIST}?action=threshold.update&limit=2&offset=1")).json()

    assert len(body["entries"]) == 2
    # The point of the field: a truncated audit view that does not admit it is
    # worse than no audit view.
    assert body["total"] == 5
    assert body["limit"] == 2
    assert body["offset"] == 1
    assert [e["details"]["n"] for e in body["entries"]] == [3, 2]


@pytest.mark.asyncio
async def test_filters_by_action_and_actor(client, db):
    await _seed(
        db,
        [
            ("arik", "threshold.update", None, {}),
            ("dana", "threshold.update", None, {}),
            ("arik", "alert.mute", None, {}),
        ],
    )
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    by_action = (await client.get(f"{LIST}?action=threshold.update")).json()
    assert by_action["total"] == 2

    by_actor = (await client.get(f"{LIST}?actor=arik")).json()
    assert by_actor["total"] == 2

    both = (await client.get(f"{LIST}?action=alert.mute&actor=arik")).json()
    assert both["total"] == 1


@pytest.mark.asyncio
async def test_actions_list_is_distinct_and_sorted(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    await _seed(
        db,
        [
            ("arik", "threshold.update", None, {}),
            ("arik", "threshold.update", None, {}),
            ("arik", "alert.mute", None, {}),
        ],
    )

    actions = (await client.get(ACTIONS)).json()

    # Deduplicated, sorted, and inclusive of whatever else the app audited —
    # the endpoint exists so the UI filter offers real values, not a
    # hardcoded list that drifts.
    assert actions == sorted(set(actions))
    assert "alert.mute" in actions
    assert "threshold.update" in actions
    assert actions.count("threshold.update") == 1


@pytest.mark.asyncio
async def test_limit_is_bounded(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    assert (await client.get(f"{LIST}?limit=99999")).status_code == 422
    assert (await client.get(f"{LIST}?limit=0")).status_code == 422
    assert (await client.get(f"{LIST}?offset=-1")).status_code == 422


@pytest.mark.asyncio
async def test_csv_export_has_bom_header_row_and_attachment_name(client, db):
    await _seed(db, [("arik", "threshold.update", "ויברציה", {"to": 7.1})])
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    resp = await client.get(EXPORT)

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment" in resp.headers["content-disposition"]
    assert "pulse-audit-" in resp.headers["content-disposition"]
    # Names who pulled the file, so an exported artifact found later traces
    # back to a person.
    assert resp.headers["x-exported-by"] == "national"

    text = resp.text
    # The BOM is load-bearing: without it Excel on Windows renders the Hebrew
    # entity column as mojibake, which is where a committee pack gets built.
    assert text.startswith("﻿")
    assert "id,timestamp_utc,actor,action,entity,details" in text
    assert "threshold.update" in text
    assert "ויברציה" in text


@pytest.mark.asyncio
async def test_csv_export_honours_filters(client, db):
    await _seed(
        db,
        [
            ("arik", "threshold.update", "keep", {}),
            ("dana", "alert.mute", "drop", {}),
        ],
    )
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    text = (await client.get(f"{EXPORT}?action=threshold.update")).text

    assert "keep" in text
    assert "drop" not in text


@pytest.mark.asyncio
async def test_export_with_no_matching_rows_is_header_only(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    text = (await client.get(f"{EXPORT}?action=nothing.matches.this")).text

    assert text.startswith("﻿")
    rows = [line for line in text.splitlines() if line.strip()]
    assert len(rows) == 1
