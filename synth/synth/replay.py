"""Replay synthetic compressor data through the ingest endpoint — the first
ingest adapter (ingestion design spec 2026-09-28, §7), following the same
contract every hardware adapter will (§8).

    uv run python -m synth.replay --url https://…/api/ingest/v1/readings \\
        --token $PULSE_INGEST_TOKEN --instance compressor-00050 --seed 50 \\
        --start 2026-09-01T00:00Z --days 14 --cadence 60 --speed max \\
        --equipment-key compressor-1 [--panel-key panel-main] [--out batches.jsonl]

* **Time mapping.** `ts = start + t_days` (synth is pure in `t_days`), sent
  as UTC. `--speed max` sends history as fast as accepted, in chunks of up to
  `--batch-size` (5,000) — mind the server's 48 h max age, which tests relax.
  `--speed realtime` sends each timestamp when the wall clock reaches it,
  like a live gateway; any already in the past (`--start now-24h`) are
  caught up at once first, so a restarted run resumes on the clock (the
  public demo's replay branch, deploy/public-demo/README.md).
  `--speed <x>` paces `x` times faster than real time from launch.
* **Signals** (the spec's two first targets, physics-first per ADR 0003):
  `<equipment-key>/vibration_rms` from `vibration.vibration_rms_at`, and
  `<panel-key>/current_l1..l3` as the RMS of the composed panel aggregate
  current (what a true-RMS clamp reports), with a small deterministic
  per-phase offset because synth models one phase.
* **Labels never enter a payload.** With `--out` (dry run) the exact request
  bodies go to that JSONL file and `labels.labels_at` goes to a separate
  `<name>.labels.jsonl` sidecar, so a test can compare engine findings to
  ground truth without the interface ever carrying labels a device can't.
* **Adapter behavior (§8):** retry 429/5xx/network errors with the SAME body
  and exponential backoff (2 s up to 5 min, jittered) — safe because ingest
  is idempotent; treat a 200 as final even when it lists rejects (logged);
  never retry a 4xx.

Stdlib HTTP only (`urllib.request`) and no import of `backend` (synth spec §1).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from synth.compose import compose_aggregate
from synth.instance import CompressorInstance, sample_instance
from synth.labels import labels_at
from synth.vibration import vibration_rms_at

MAX_BATCH = 5_000
#: Per-phase multipliers on the one modeled phase's RMS current: a real
#: three-phase panel is never perfectly balanced, and identical phases would
#: hide a phase-mapping bug in an adapter.
PHASE_FACTORS: tuple[float, float, float] = (1.0, 1.015, 0.985)
BACKOFF_BASE_S = 2.0
BACKOFF_MAX_S = 300.0
MAX_ATTEMPTS = 30

Reading = dict[str, Any]
Body = dict[str, Any]


class IngestRejected(RuntimeError):
    """A 4xx: retrying the same body cannot succeed (bad token, too big, bad JSON)."""


class IngestUnavailable(RuntimeError):
    """Gave up after `MAX_ATTEMPTS` retryable failures."""


def _clock() -> datetime:
    return datetime.now(UTC)


def parse_start(raw: str, now: datetime | None = None) -> datetime:
    """An RFC 3339 instant with an explicit offset, as UTC — or `now` /
    `now-<N>h` (floored to the minute), so a long-running replay can be
    restarted without editing its command line."""
    if raw == "now" or raw.startswith("now-"):
        base = (now or _clock()).astimezone(UTC).replace(second=0, microsecond=0)
        if raw == "now":
            return base
        hours = raw.removeprefix("now-")
        if not hours.endswith("h"):
            raise ValueError(f"--start relative to now must be now-<N>h: {raw!r}")
        return base - timedelta(hours=float(hours[:-1]))
    ts = datetime.fromisoformat(raw)
    if ts.tzinfo is None:
        raise ValueError(f"--start needs an explicit offset (Z or +03:00): {raw!r}")
    return ts.astimezone(UTC)


def iso_utc(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat().replace("+00:00", "Z")


def timestamps(start: datetime, *, days: float, cadence_s: int) -> list[datetime]:
    """`start`, `start + cadence`, … `start + days`, both ends inclusive."""
    n = int(days * 86_400 // cadence_s)
    return [start + timedelta(seconds=k * cadence_s) for k in range(n + 1)]


def t_days_at(start: datetime, ts: datetime) -> float:
    return (ts - start).total_seconds() / 86_400


def readings_at(
    instance: CompressorInstance,
    start: datetime,
    ts: datetime,
    *,
    equipment_key: str,
    panel_key: str,
) -> list[Reading]:
    """The four readings a gateway would post for `ts`."""
    t_days = t_days_at(start, ts)
    stamp = iso_utc(ts)
    rows: list[Reading] = [
        {
            "point": f"{equipment_key}/vibration_rms",
            "ts": stamp,
            "value": round(vibration_rms_at(instance, t_days), 3),
            "unit": "mm/s",
        }
    ]
    aggregate = compose_aggregate(instance, t_days).aggregate_current
    rms = float(np.sqrt(np.mean(np.square(aggregate))))
    for phase, factor in enumerate(PHASE_FACTORS, start=1):
        rows.append(
            {
                "point": f"{panel_key}/current_l{phase}",
                "ts": stamp,
                "value": round(rms * factor, 2),
                "unit": "A",
            }
        )
    return rows


def due_fn(*, start: datetime, speed: float, launched: datetime) -> Callable[[datetime], datetime]:
    """When a paced run sends the readings stamped `ts`.

    `realtime` (speed 1): at `ts` itself — a `--start` in the past is caught
    up at once and the run then tracks the wall clock like a live gateway, so
    a restarted run never lags. `<x>`: `launched + (ts - start) / x`.
    """
    if speed == 1.0:
        return lambda ts: ts
    return lambda ts: launched + (ts - start) / speed


def paced_groups(
    stamps: Sequence[datetime],
    *,
    due: Callable[[datetime], datetime],
    now: Callable[[], datetime],
    sleep: Callable[[float], Any],
    max_stamps: int,
) -> Iterator[list[datetime]]:
    """Group `stamps` into sends: every stamp already due goes out together
    (up to `max_stamps` per batch); otherwise sleep until the next one is."""
    i = 0
    while i < len(stamps):
        wait = (due(stamps[i]) - now()).total_seconds()
        if wait > 0:
            sleep(wait)
        cutoff = max(now(), due(stamps[i]))
        group: list[datetime] = []
        while i < len(stamps) and len(group) < max_stamps and due(stamps[i]) <= cutoff:
            group.append(stamps[i])
            i += 1
        yield group


def labels_row(instance: CompressorInstance, start: datetime, ts: datetime) -> dict[str, Any]:
    labels = labels_at(instance, t_days_at(start, ts))
    return {
        "ts": iso_utc(ts),
        "fault_type": labels.fault_type,
        "severity": labels.severity,
        "rul_days": labels.rul_days,
    }


def chunk(readings: Sequence[Reading], size: int) -> Iterator[list[Reading]]:
    for i in range(0, len(readings), size):
        yield list(readings[i : i + size])


def backoff_s(attempt: int) -> float:
    """Exponential backoff before retry number `attempt + 1` (2 s … 5 min)."""
    return min(BACKOFF_MAX_S, BACKOFF_BASE_S * 2.0 ** min(attempt, 16))


def _default_jitter(delay: float) -> float:
    return delay * random.uniform(1.0, 1.25)


def post_batch(
    url: str,
    token: str,
    body: Body,
    *,
    opener: Callable[..., Any] = urllib.request.urlopen,
    sleep: Callable[[float], Any] = time.sleep,
    jitter: Callable[[float], float] = _default_jitter,
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    """POST one body; retry 429/5xx/network errors with the SAME bytes.

    Returns the parsed 200 response (final, even with rejects). Raises
    `IngestRejected` on any other 4xx and `IngestUnavailable` after
    `MAX_ATTEMPTS` retryable failures.
    """
    data = json.dumps(body, separators=(",", ":"), allow_nan=True).encode()
    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    for attempt in range(MAX_ATTEMPTS):
        try:
            with opener(request, timeout=timeout_s) as resp:
                result: dict[str, Any] = json.loads(resp.read())
            for reject in result.get("rejected", []):
                print(f"replay: rejected {reject}", file=sys.stderr)
            return result
        except urllib.error.HTTPError as exc:
            if exc.code != 429 and exc.code < 500:
                raise IngestRejected(f"HTTP {exc.code}: {exc.read()[:500]!r}") from exc
            reason = f"HTTP {exc.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            reason = str(exc)
        delay = jitter(backoff_s(attempt))
        print(f"replay: {reason}; retrying in {delay:.0f}s", file=sys.stderr)
        sleep(delay)
    raise IngestUnavailable(f"gave up after {MAX_ATTEMPTS} attempts")


def labels_path_for(out: Path) -> Path:
    return out.with_name(out.stem + ".labels.jsonl")


def _body(readings: list[Reading], sent_at: str) -> Body:
    return {"sent_at": sent_at, "readings": readings}


def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    with path.open("w") as fh:
        for row in rows:
            fh.write(json.dumps(row, separators=(",", ":")) + "\n")


def _parse_speed(raw: str) -> float:
    if raw == "max":
        return math.inf
    if raw == "realtime":
        return 1.0
    speed = float(raw)
    if speed <= 0:
        raise argparse.ArgumentTypeError("--speed must be max, realtime or a positive factor")
    return speed


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m synth.replay", description=__doc__.split("\n")[0])
    p.add_argument("--url", help="…/api/ingest/v1/readings (not needed with --out)")
    p.add_argument("--token", default=os.environ.get("PULSE_INGEST_TOKEN"),
                   help="bearer token (default: $PULSE_INGEST_TOKEN)")
    p.add_argument("--instance", required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--start", type=parse_start, required=True)
    p.add_argument("--days", type=float, default=14.0)
    p.add_argument("--cadence", type=int, default=60, help="seconds between readings")
    p.add_argument("--speed", type=_parse_speed, default=math.inf, help="max | realtime | <x>")
    p.add_argument("--equipment-key", required=True)
    p.add_argument("--panel-key", default="panel-main")
    p.add_argument("--batch-size", type=int, default=MAX_BATCH)
    p.add_argument("--out", type=Path, help="dry run: write request bodies here instead")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if not 0 < args.batch_size <= MAX_BATCH:
        print(f"error: --batch-size must be 1..{MAX_BATCH}", file=sys.stderr)
        return 2
    instance = sample_instance(args.instance, args.seed)
    stamps = timestamps(args.start, days=args.days, cadence_s=args.cadence)

    def readings_for(ts: datetime) -> list[Reading]:
        return readings_at(
            instance, args.start, ts, equipment_key=args.equipment_key, panel_key=args.panel_key
        )

    if args.out is not None:
        readings = [r for ts in stamps for r in readings_for(ts)]
        _write_jsonl(
            args.out,
            (_body(b, max(r["ts"] for r in b)) for b in chunk(readings, args.batch_size)),
        )
        _write_jsonl(labels_path_for(args.out), (labels_row(instance, args.start, ts)
                                                  for ts in stamps))
        print(f"replay: wrote {len(readings)} readings to {args.out}", file=sys.stderr)
        return 0

    if not args.url or not args.token:
        print("error: --url and --token (or $PULSE_INGEST_TOKEN) are required", file=sys.stderr)
        return 2

    def send(batch: list[Reading]) -> None:
        result = post_batch(args.url, args.token, _body(batch, iso_utc(datetime.now(UTC))))
        print(
            f"replay: {batch[0]['ts']}..{batch[-1]['ts']} accepted={result['accepted']} "
            f"duplicates={result['duplicates']} rejected={len(result['rejected'])}",
            file=sys.stderr,
        )

    try:
        if math.isinf(args.speed):
            readings = [r for ts in stamps for r in readings_for(ts)]
            for batch in chunk(readings, args.batch_size):
                send(batch)
        else:
            due = due_fn(start=args.start, speed=args.speed, launched=_clock())
            per_stamp = len(readings_for(stamps[0]))
            for group in paced_groups(stamps, due=due, now=_clock, sleep=time.sleep,
                                      max_stamps=max(1, args.batch_size // per_stamp)):
                send([r for ts in group for r in readings_for(ts)])
    except (IngestRejected, IngestUnavailable) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
