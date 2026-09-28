"""`POST /api/ingest/v1/readings` (ingestion spec §4): batching, per-reading
rejects, idempotency on the (ts, point_id) key, the 48 h / +5 min bounds,
clock-skew recording, token auth, provenance and the phase-load derivation.
"""

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.api import ingest as ingest_api
from app.ingest import cli, service
from app.models.fleet import Branch, BranchSize, Equipment, MonitoringPoint, PointSource, Region
from app.models.ingest import IngestToken
from app.models.reading import Reading

URL = "/api/ingest/v1/readings"


def session_factory_for(db):
    @asynccontextmanager
    async def factory():
        yield db

    return factory


async def make_branch(db) -> Branch:
    branch = Branch(name=f"b-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.commit()
    return branch


async def cli_run(db, *argv: str) -> int:
    return await cli.main(list(argv), session_factory=session_factory_for(db))


async def map_point(db, branch: Branch, key: str, parameter: str, *extra: str) -> MonitoringPoint:
    assert (
        await cli_run(
            db, "map-point", "--branch", str(branch.id), "--key", key,
            "--parameter", parameter, "--source", "replay", *extra,
        )
        == 0
    )
    stmt = (
        select(MonitoringPoint)
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .where(Equipment.branch_id == branch.id, MonitoringPoint.external_key == key)
    )
    return (await db.execute(stmt)).scalar_one()


async def issue(db, branch: Branch, capsys, source: str = "replay") -> str:
    assert (
        await cli_run(
            db, "issue", "--branch", str(branch.id), "--name", f"gw-{uuid4().hex[:6]}",
            "--source", source,
        )
        == 0
    )
    return capsys.readouterr().out.strip().splitlines()[-1]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def iso(ts: datetime) -> str:
    return ts.isoformat().replace("+00:00", "Z")


def now_minute() -> datetime:
    return datetime.now(UTC).replace(second=0, microsecond=0)


@pytest.fixture()
async def site(db, capsys):
    branch = await make_branch(db)
    vib = await map_point(db, branch, "compressor-1/vibration_rms", "vibration_rms")
    token = await issue(db, branch, capsys)
    return {"branch": branch, "vib": vib, "token": token}


async def values_for(db, point_id: int) -> list[tuple[datetime, float, int]]:
    rows = (
        await db.execute(
            select(Reading.ts, Reading.value, Reading.quality)
            .where(Reading.point_id == point_id)
            .order_by(Reading.ts)
        )
    ).all()
    return [tuple(r) for r in rows]


@pytest.mark.asyncio
async def test_valid_batch_is_written_as_utc(client, db, site):
    t = now_minute() - timedelta(minutes=5)
    israel = (t + timedelta(minutes=1)).astimezone(ZoneInfo("Asia/Jerusalem")).isoformat()
    body = {
        "sent_at": iso(datetime.now(UTC)),
        "readings": [
            {"point": "compressor-1/vibration_rms", "ts": iso(t), "value": 2.41, "unit": "mm/s"},
            {"point": "compressor-1/vibration_rms", "ts": israel, "value": 2.5, "unit": "mm/s",
             "quality": 1},
        ],
    }
    resp = await client.post(URL, json=body, headers=auth(site["token"]))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"accepted": 2, "duplicates": 0, "rejected": []}
    assert await values_for(db, site["vib"].id) == [
        (t, 2.41, 0),
        (t + timedelta(minutes=1), 2.5, 1),
    ]


@pytest.mark.asyncio
async def test_same_body_twice_is_a_no_op_and_first_write_wins(client, db, site):
    t = now_minute() - timedelta(minutes=5)
    reading = {"point": "compressor-1/vibration_rms", "ts": iso(t), "value": 2.41, "unit": "mm/s"}
    body = {"sent_at": iso(datetime.now(UTC)), "readings": [reading]}
    first = await client.post(URL, json=body, headers=auth(site["token"]))
    assert first.json() == {"accepted": 1, "duplicates": 0, "rejected": []}
    again = await client.post(URL, json=body, headers=auth(site["token"]))
    assert again.json() == {"accepted": 0, "duplicates": 1, "rejected": []}

    changed = {"sent_at": body["sent_at"], "readings": [{**reading, "value": 9.9}]}
    third = await client.post(URL, json=changed, headers=auth(site["token"]))
    assert third.json() == {"accepted": 0, "duplicates": 1, "rejected": []}
    assert await values_for(db, site["vib"].id) == [(t, 2.41, 0)]


@pytest.mark.asyncio
async def test_each_reject_reason_while_valid_readings_still_land(client, db, site, capsys):
    now = now_minute()
    # a device-owned point in the same branch: a replay token must not write it
    other = await map_point(db, site["branch"], "compressor-2/vibration_rms", "vibration_rms")
    device_owned = MonitoringPoint(
        equipment_id=other.equipment_id, parameter="vibration_rms", unit="mm/s", nominal=2.2,
        source=PointSource.DEVICE, external_key="compressor-2/vibration_rms_dev",
    )
    db.add(device_owned)
    await db.commit()

    def r(**kw):
        base = {"point": "compressor-1/vibration_rms", "ts": iso(now), "value": 2.0, "unit": "mm/s"}
        return {**base, **kw}

    readings = [
        r(point="nope/vibration_rms"),  # 0
        r(unit="in/s"),  # 1
        r(ts=now.replace(tzinfo=None).isoformat()),  # 2 naive
        r(ts="yesterday"),  # 3
        r(ts=iso(now - timedelta(hours=48, minutes=1))),  # 4
        r(ts=iso(now + timedelta(minutes=6))),  # 5
        r(point="compressor-2/vibration_rms_dev"),  # 6 device point, replay token
        r(ts=iso(now - timedelta(minutes=1))),  # 7 valid
        r(ts=iso(now + timedelta(minutes=4))),  # 8 valid (inside +5 min)
        r(ts=iso(now - timedelta(minutes=2)), value=float("nan")),  # 9
    ]
    # json.dumps emits the bare `NaN` token a buggy device could send
    raw = json.dumps({"sent_at": iso(datetime.now(UTC)), "readings": readings})
    resp = await client.post(
        URL, content=raw, headers={**auth(site["token"]), "Content-Type": "application/json"}
    )
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert out["accepted"] == 2
    assert out["duplicates"] == 0
    reasons = {x["index"]: x["reason"] for x in out["rejected"]}
    assert reasons == {
        0: "unknown_point",
        1: "unit_mismatch",
        2: "bad_ts",
        3: "bad_ts",
        4: "too_old",
        5: "too_far_future",
        6: "source_mismatch",
        9: "non_finite",
    }
    # the response names the offending key (spec §9)
    assert out["rejected"][0]["point"] == "nope/vibration_rms"
    assert len(await values_for(db, site["vib"].id)) == 2


@pytest.mark.asyncio
async def test_token_cannot_address_another_branchs_point(client, db, site, capsys):
    other_branch = await make_branch(db)
    other_point = await map_point(db, other_branch, "compressor-9/vibration_rms", "vibration_rms")
    body = {
        "sent_at": iso(datetime.now(UTC)),
        "readings": [
            {"point": "compressor-9/vibration_rms", "ts": iso(now_minute()), "value": 1.0,
             "unit": "mm/s"},
        ],
    }
    resp = await client.post(URL, json=body, headers=auth(site["token"]))
    assert resp.json()["rejected"][0]["reason"] == "unknown_point"
    assert await values_for(db, other_point.id) == []


@pytest.mark.asyncio
async def test_sim_point_is_never_ingest_writable(client, db, site):
    sim = MonitoringPoint(
        equipment_id=site["vib"].equipment_id, parameter="vibration_rms", unit="mm/s",
        nominal=2.2, external_key="compressor-1/sim_twin",
    )
    db.add(sim)
    await db.commit()
    body = {
        "sent_at": iso(datetime.now(UTC)),
        "readings": [
            {"point": "compressor-1/sim_twin", "ts": iso(now_minute()), "value": 1.0,
             "unit": "mm/s"},
        ],
    }
    resp = await client.post(URL, json=body, headers=auth(site["token"]))
    assert resp.json()["rejected"] == [
        {"index": 0, "reason": "source_mismatch", "point": "compressor-1/sim_twin"}
    ]


@pytest.mark.asyncio
async def test_auth_failures_are_401(client, db, site, monkeypatch):
    body = {"sent_at": iso(datetime.now(UTC)), "readings": []}
    assert (await client.post(URL, json=body)).status_code == 401
    assert (await client.post(URL, json=body, headers=auth("pulse_ingest_nope"))).status_code == 401
    assert (
        await client.post(URL, json=body, headers={"Authorization": site["token"]})
    ).status_code == 401

    assert await cli_run(db, "revoke", "--id", str(
        (await db.execute(select(IngestToken.id))).scalar_one()
    )) == 0
    assert (await client.post(URL, json=body, headers=auth(site["token"]))).status_code == 401


@pytest.mark.asyncio
async def test_token_of_a_source_this_instance_forbids_is_401(
    client, db, site, capsys, monkeypatch
):
    monkeypatch.setattr(cli.settings, "ingest_allowed_sources", "replay,device")
    device_token = await issue(db, site["branch"], capsys, source="device")
    monkeypatch.setattr(cli.settings, "ingest_allowed_sources", "replay")
    body = {"sent_at": iso(datetime.now(UTC)), "readings": []}
    resp = await client.post(URL, json=body, headers=auth(device_token))
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_contract_violations_are_422(client, site):
    h = auth(site["token"])
    ok = {
        "point": "compressor-1/vibration_rms", "ts": iso(now_minute()), "value": 1, "unit": "mm/s"
    }
    sent = iso(datetime.now(UTC))
    assert (
        await client.post(
            URL, content=b"{not json", headers={**h, "Content-Type": "application/json"}
        )
    ).status_code == 422
    assert (
        await client.post(URL, json={"sent_at": sent, "readings": [{**ok, "extra": 1}]}, headers=h)
    ).status_code == 422
    assert (
        await client.post(URL, json={"sent_at": sent, "readings": [ok], "labels": []}, headers=h)
    ).status_code == 422
    naive_sent = datetime.now(UTC).replace(tzinfo=None).isoformat()
    assert (
        await client.post(URL, json={"sent_at": naive_sent, "readings": [ok]}, headers=h)
    ).status_code == 422
    assert (
        await client.post(
            URL, json={"sent_at": sent, "readings": [{**ok, "quality": 7}]}, headers=h
        )
    ).status_code == 422


@pytest.mark.asyncio
async def test_oversized_batches_are_413(client, site):
    h = auth(site["token"])
    ok = {
        "point": "compressor-1/vibration_rms", "ts": iso(now_minute()), "value": 1, "unit": "mm/s"
    }
    sent = iso(datetime.now(UTC))
    too_many = await client.post(URL, json={"sent_at": sent, "readings": [ok] * 5001}, headers=h)
    assert too_many.status_code == 413
    big = {"sent_at": sent, "readings": [{**ok, "point": "x" * 300_000}] * 4}
    assert (await client.post(URL, json=big, headers=h)).status_code == 413


@pytest.mark.asyncio
async def test_last_seen_and_clock_skew_are_recorded(client, db, site):
    sent = datetime.now(UTC) - timedelta(seconds=45)
    resp = await client.post(
        URL, json={"sent_at": iso(sent), "readings": []}, headers=auth(site["token"])
    )
    assert resp.status_code == 200
    row = (await db.execute(select(IngestToken))).scalar_one()
    await db.refresh(row)
    assert row.last_seen_at is not None
    assert row.last_skew_s == pytest.approx(-45, abs=5)


@pytest.mark.asyncio
async def test_panel_current_derives_phase_load_with_same_source(client, db, capsys):
    branch = await make_branch(db)
    current = await map_point(
        db, branch, "panel-main/current_l1", "panel_current_l1", "--rated-current-a", "200"
    )
    token = await issue(db, branch, capsys)
    t = now_minute()
    body = {
        "sent_at": iso(datetime.now(UTC)),
        "readings": [
            {"point": "panel-main/current_l1", "ts": iso(t), "value": 61.3, "unit": "A"},
        ],
    }
    resp = await client.post(URL, json=body, headers=auth(token))
    assert resp.json() == {"accepted": 1, "duplicates": 0, "rejected": []}
    derived = (
        await db.execute(
            select(MonitoringPoint).where(
                MonitoringPoint.equipment_id == current.equipment_id,
                MonitoringPoint.parameter == "phase_load_l1",
            )
        )
    ).scalar_one()
    assert derived.source == "replay"
    [(ts, value, _q)] = await values_for(db, derived.id)
    assert ts == t
    assert value == pytest.approx(61.3 / 200 * 100)


@pytest.mark.asyncio
async def test_panel_current_without_rating_is_charted_but_not_derived(client, db, capsys):
    branch = await make_branch(db)
    current = await map_point(db, branch, "panel-main/current_l2", "panel_current_l2")
    token = await issue(db, branch, capsys)
    body = {
        "sent_at": iso(datetime.now(UTC)),
        "readings": [
            {"point": "panel-main/current_l2", "ts": iso(now_minute()), "value": 40.0, "unit": "A"},
        ],
    }
    resp = await client.post(URL, json=body, headers=auth(token))
    assert resp.json()["accepted"] == 1
    assert len(await values_for(db, current.id)) == 1
    derived = (
        await db.execute(
            select(MonitoringPoint.id).where(MonitoringPoint.parameter == "phase_load_l2")
        )
    ).scalar_one()
    assert await values_for(db, derived) == []


def test_phase_load_derivation_is_table_driven():
    assert service.derived_phase_load("panel_current_l3", 50.0, {"rated_current_a": 250}) == (
        "phase_load_l3",
        pytest.approx(20.0),
    )
    assert service.derived_phase_load("panel_current_l3", 50.0, {}) is None
    assert service.derived_phase_load("panel_current_l3", 50.0, {"rated_current_a": 0}) is None
    assert service.derived_phase_load("vibration_rms", 5.0, {"rated_current_a": 250}) is None


@pytest.mark.asyncio
async def test_database_down_is_503(client, site, monkeypatch):
    async def boom(*args, **kwargs):
        raise OperationalError("select 1", {}, Exception("connection refused"))

    monkeypatch.setattr(ingest_api.service, "ingest", boom)
    body = {"sent_at": iso(datetime.now(UTC)), "readings": []}
    resp = await client.post(URL, json=body, headers=auth(site["token"]))
    assert resp.status_code == 503


def test_rate_limit_is_keyed_per_token_not_per_ip():
    from starlette.requests import Request

    def req(token: str) -> Request:
        return Request(
            {"type": "http", "headers": [(b"authorization", f"Bearer {token}".encode())],
             "client": ("10.0.0.1", 0)}
        )

    a = ingest_api._token_rate_key(req("pulse_ingest_a"))
    b = ingest_api._token_rate_key(req("pulse_ingest_b"))
    assert a != b
    assert "pulse_ingest_a" not in a


def test_openapi_documents_the_raw_body_contract():
    from app.main import app

    body = app.openapi()["paths"][URL]["post"]["requestBody"]
    schema = body["content"]["application/json"]["schema"]
    assert "$defs" not in json.dumps(schema)
    assert set(schema["properties"]["readings"]["items"]["properties"]) == {
        "point", "ts", "value", "unit", "quality",
    }
