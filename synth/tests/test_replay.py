"""synth.replay — the first ingest adapter (ingestion spec §7, §8, §11):
time mapping, batching, retry on a stubbed 503, final-on-200, and that no
label ever leaks into a request body.
"""
from __future__ import annotations

import io
import json
import urllib.error
from datetime import UTC, datetime, timedelta

import pytest

from synth import replay
from synth.instance import sample_instance
from synth.labels import labels_at
from synth.vibration import vibration_rms_at

START = datetime(2026, 9, 1, tzinfo=UTC)
READING_KEYS = {"point", "ts", "value", "unit", "quality"}


def test_start_must_carry_an_offset():
    assert replay.parse_start("2026-09-01T00:00Z") == START
    assert replay.parse_start("2026-09-01T03:00+03:00") == START
    with pytest.raises(ValueError):
        replay.parse_start("2026-09-01T00:00")


def test_time_mapping_is_start_plus_t_days():
    ts = replay.timestamps(START, days=1, cadence_s=3600)
    assert len(ts) == 25  # both ends inclusive
    assert ts[0] == START
    assert ts[-1] == START + timedelta(days=1)
    assert replay.t_days_at(START, START + timedelta(hours=36)) == pytest.approx(1.5)


def test_readings_carry_the_two_first_signals_in_canonical_units():
    inst = sample_instance("compressor-00050", 50)
    ts = START + timedelta(days=10)
    rows = replay.readings_at(inst, START, ts, equipment_key="compressor-1", panel_key="panel-main")
    by_point = {r["point"]: r for r in rows}
    assert set(by_point) == {
        "compressor-1/vibration_rms",
        "panel-main/current_l1",
        "panel-main/current_l2",
        "panel-main/current_l3",
    }
    vib = by_point["compressor-1/vibration_rms"]
    assert vib["unit"] == "mm/s"
    assert vib["value"] == pytest.approx(vibration_rms_at(inst, 10.0), abs=1e-3)
    assert vib["ts"] == "2026-09-11T00:00:00Z"
    currents = [by_point[f"panel-main/current_l{n}"]["value"] for n in (1, 2, 3)]
    assert all(r["unit"] == "A" for r in rows if r["point"].startswith("panel-main/"))
    assert len(set(currents)) == 3  # small deterministic per-phase offset
    assert max(currents) / min(currents) < 1.05
    assert all(set(r) <= READING_KEYS for r in rows)


def test_timestamps_are_sent_as_utc():
    inst = sample_instance("compressor-00050", 50)
    local_start = replay.parse_start("2026-09-01T03:00+03:00")
    rows = replay.readings_at(inst, local_start, local_start, equipment_key="c", panel_key="p")
    assert {r["ts"] for r in rows} == {"2026-09-01T00:00:00Z"}


def test_labels_row_is_the_ground_truth_view():
    inst = sample_instance("compressor-00050", 50)
    ts = START + timedelta(days=14)
    row = replay.labels_row(inst, START, ts)
    truth = labels_at(inst, 14.0)
    assert row == {
        "ts": "2026-09-15T00:00:00Z",
        "fault_type": truth.fault_type,
        "severity": truth.severity,
        "rul_days": truth.rul_days,
    }


def test_max_speed_batches_are_capped():
    readings = [{"point": "p/x", "ts": "t", "value": 1.0, "unit": "A"}] * 12_001
    sizes = [len(b) for b in replay.chunk(readings, 5_000)]
    assert sizes == [5_000, 5_000, 2_001]


def test_dry_run_writes_bodies_and_a_separate_labels_file(tmp_path):
    out = tmp_path / "batches.jsonl"
    code = replay.main(
        [
            "--instance", "compressor-00050", "--seed", "50", "--start", "2026-09-01T00:00Z",
            "--days", "2", "--cadence", "900", "--equipment-key", "compressor-1",
            "--batch-size", "100", "--out", str(out),
        ]
    )
    assert code == 0
    bodies = [json.loads(line) for line in out.read_text().splitlines()]
    n_ts = 2 * 96 + 1
    assert sum(len(b["readings"]) for b in bodies) == 4 * n_ts
    assert all(len(b["readings"]) <= 100 for b in bodies)
    for body in bodies:
        assert set(body) == {"sent_at", "readings"}
        assert all(set(r) <= READING_KEYS for r in body["readings"])
        # dry-run bodies are deterministic: sent_at is the batch's newest ts
        assert body["sent_at"] == max(r["ts"] for r in body["readings"])
    blob = out.read_text()
    for label_word in ("fault_type", "severity", "rul_days", "bearing_wear"):
        assert label_word not in blob

    labels_path = replay.labels_path_for(out)
    assert labels_path == tmp_path / "batches.labels.jsonl"
    labels = [json.loads(line) for line in labels_path.read_text().splitlines()]
    assert len(labels) == n_ts
    assert set(labels[0]) == {"ts", "fault_type", "severity", "rul_days"}


class _Resp(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("http://x", code, "err", {}, io.BytesIO(b"{}"))  # type: ignore[arg-type]


def test_retries_503_with_backoff_then_accepts():
    calls: list[bytes] = []
    delays: list[float] = []
    outcomes: list[object] = [
        _http_error(503),
        urllib.error.URLError("connection refused"),
        _http_error(429),
        _Resp(json.dumps({"accepted": 1, "duplicates": 0, "rejected": []}).encode()),
    ]

    def opener(request, timeout):
        calls.append(request.data)
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    body = {"sent_at": "2026-09-01T00:00:00Z", "readings": []}
    result = replay.post_batch(
        "http://x/api/ingest/v1/readings", "tok", body, opener=opener, sleep=delays.append,
        jitter=lambda d: d,
    )
    assert result["accepted"] == 1
    assert len(calls) == 4
    assert len(set(calls)) == 1  # the SAME body every time (ingest is idempotent)
    assert delays == [2.0, 4.0, 8.0]


def test_backoff_is_capped_at_five_minutes():
    assert replay.backoff_s(0) == 2.0
    assert replay.backoff_s(20) == 300.0


def test_200_with_rejects_is_final_and_4xx_is_never_retried():
    delays: list[float] = []

    def opener_ok(request, timeout):
        return _Resp(
            json.dumps(
                {"accepted": 0, "duplicates": 0,
                 "rejected": [{"index": 0, "reason": "unknown_point", "point": "x/y"}]}
            ).encode()
        )

    body = {"sent_at": "2026-09-01T00:00:00Z", "readings": []}
    result = replay.post_batch("http://x", "tok", body, opener=opener_ok, sleep=delays.append)
    assert result["rejected"][0]["reason"] == "unknown_point"
    assert delays == []

    for code in (401, 413, 422):
        attempts = []

        def opener_4xx(request, timeout, code=code, attempts=attempts):
            attempts.append(1)
            raise _http_error(code)

        with pytest.raises(replay.IngestRejected):
            replay.post_batch("http://x", "tok", body, opener=opener_4xx, sleep=delays.append)
        assert len(attempts) == 1
    assert delays == []


def test_request_is_a_bearer_json_post():
    seen = {}

    def opener(request, timeout):
        seen["method"] = request.get_method()
        seen["auth"] = request.get_header("Authorization")
        seen["type"] = request.get_header("Content-type")
        return _Resp(b'{"accepted": 0, "duplicates": 0, "rejected": []}')

    replay.post_batch("http://x", "pulse_ingest_abc", {"sent_at": "s", "readings": []},
                      opener=opener, sleep=lambda s: None)
    assert seen == {
        "method": "POST", "auth": "Bearer pulse_ingest_abc", "type": "application/json"
    }


# --- paced sending: the public demo's live replay branch (spec §7, §12 step 5) ---

NOW = datetime(2026, 9, 28, 10, 15, 42, tzinfo=UTC)


def test_start_can_be_relative_to_now_floored_to_the_minute():
    assert replay.parse_start("now", now=NOW) == datetime(2026, 9, 28, 10, 15, tzinfo=UTC)
    assert replay.parse_start("now-24h", now=NOW) == datetime(2026, 9, 27, 10, 15, tzinfo=UTC)
    with pytest.raises(ValueError):
        replay.parse_start("now+2h", now=NOW)


class _FakeClock:
    def __init__(self, now: datetime):
        self.now = now
        self.slept: list[float] = []

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += timedelta(seconds=seconds)


def test_realtime_catches_up_past_stamps_then_tracks_the_clock():
    """A --start in the past (a restart, or seeding a day of history) is sent
    at once; after that each stamp goes out when the wall clock reaches it."""
    clock = _FakeClock(NOW.replace(second=0))
    start = clock.now - timedelta(minutes=3)
    stamps = replay.timestamps(start, days=5 / 1440, cadence_s=60)  # -3 .. +2 min
    due = replay.due_fn(start=start, speed=1.0, launched=clock.now)

    groups = list(replay.paced_groups(stamps, due=due, now=clock, sleep=clock.sleep,
                                      max_stamps=100))

    assert groups == [stamps[:4], [stamps[4]], [stamps[5]]]
    assert clock.slept == [60.0, 60.0]


def test_catch_up_is_chunked_to_the_batch_limit():
    clock = _FakeClock(NOW.replace(second=0))
    start = clock.now - timedelta(minutes=3)
    stamps = replay.timestamps(start, days=3 / 1440, cadence_s=60)  # -3 .. 0 min
    due = replay.due_fn(start=start, speed=1.0, launched=clock.now)

    groups = list(replay.paced_groups(stamps, due=due, now=clock, sleep=clock.sleep,
                                      max_stamps=3))

    assert groups == [stamps[:3], stamps[3:]]
    assert clock.slept == []


def test_a_speed_factor_paces_from_launch():
    clock = _FakeClock(NOW)
    stamps = replay.timestamps(START, days=2 / 1440, cadence_s=60)
    due = replay.due_fn(start=START, speed=10.0, launched=clock.now)

    groups = list(replay.paced_groups(stamps, due=due, now=clock, sleep=clock.sleep,
                                      max_stamps=100))

    assert groups == [[s] for s in stamps]
    assert clock.slept == [pytest.approx(6.0), pytest.approx(6.0)]


def test_realtime_main_sends_the_backlog_then_one_batch_per_cadence(monkeypatch):
    clock = _FakeClock(NOW)
    monkeypatch.setattr(replay, "_clock", clock)
    monkeypatch.setattr(replay.time, "sleep", clock.sleep)
    sent: list[dict] = []

    def fake_post(url, token, body):
        sent.append(body)
        return {"accepted": len(body["readings"]), "duplicates": 0, "rejected": []}

    monkeypatch.setattr(replay, "post_batch", fake_post)

    code = replay.main([
        "--url", "http://backend:8000/api/ingest/v1/readings", "--token", "tok",
        "--instance", "compressor-00050", "--seed", "50", "--start", "now-1h",
        "--days", str(3 / 24), "--cadence", "600", "--speed", "realtime",
        "--equipment-key", "compressor-1",
    ])

    assert code == 0
    # 7 past stamps (-60 .. 0 min) in one catch-up batch, then 12 live ones
    assert [len(b["readings"]) for b in sent] == [7 * 4] + [4] * 12
    assert clock.slept[0] == pytest.approx(600 - 42)  # waits for the next whole stamp
    assert sent[0]["readings"][0]["ts"] == "2026-09-28T09:15:00Z"
    assert sent[-1]["readings"][0]["ts"] == "2026-09-28T12:15:00Z"
