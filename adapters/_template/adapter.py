"""Reference skeleton for a Pulse ingest adapter (ingestion spec §8). Copy this
directory per vendor; implement `read_vendor()` and nothing else.

An adapter is any program that ends in `POST /api/ingest/v1/readings`. It must:
  1. map vendor channels to point keys in ONE static config file (mapping.json);
  2. convert values to the point's canonical unit (`scale`/`offset` there);
  3. stamp `ts` at measurement time, in UTC, on an NTP-synced clock;
  4. buffer up to 48 h, flush every 60 s or at 1,000 readings, retry
     429/5xx/network errors with backoff — never retry a 200 or a 4xx;
  5. read the token from a file or env var ($PULSE_INGEST_TOKEN), never code.

Stdlib only. Run: PULSE_INGEST_TOKEN=... python adapter.py mapping.json
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import UTC, datetime, timedelta

FLUSH_EVERY_S, FLUSH_AT, MAX_BATCH, MAX_AGE = 60, 1_000, 5_000, timedelta(hours=48)


def read_vendor() -> list[tuple[str, float, datetime]]:
    """Return new `(vendor_channel, raw_value, measured_at_utc)` samples. VENDOR-SPECIFIC."""
    raise NotImplementedError


def to_reading(cfg: dict, channel: str, raw: float, ts: datetime) -> dict | None:
    m = cfg["channels"].get(channel)
    if m is None:
        return None  # unmapped channel: ignore, don't guess
    return {
        "point": m["point"],
        "ts": ts.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "value": raw * m.get("scale", 1.0) + m.get("offset", 0.0),
        "unit": m["unit"],
    }


def post(url: str, token: str, readings: list[dict]) -> bool:
    """True when the server took the batch (200); False to keep it buffered."""
    body = {"sent_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"), "readings": readings}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            for reject in json.loads(resp.read()).get("rejected", []):
                print(f"rejected: {reject}", file=sys.stderr)  # final; fix the mapping
            return True
    except urllib.error.HTTPError as exc:
        if exc.code == 429 or exc.code >= 500:
            return False
        if exc.code == 401:
            raise SystemExit("401: token missing or revoked; alert a human") from exc
        print(f"HTTP {exc.code}: dropping this batch, not retrying", file=sys.stderr)
        return True
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return False


def run(cfg: dict, token: str) -> None:
    buffer: deque[dict] = deque()
    last_flush, failures = time.monotonic(), 0
    while True:
        for channel, raw, ts in read_vendor():
            if (r := to_reading(cfg, channel, raw, ts)) is not None:
                buffer.append(r)
        cutoff = datetime.now(UTC) - MAX_AGE  # older readings would be rejected anyway
        while buffer and datetime.fromisoformat(buffer[0]["ts"]) < cutoff:
            buffer.popleft()
        if buffer and (len(buffer) >= FLUSH_AT or time.monotonic() - last_flush >= FLUSH_EVERY_S):
            batch = [buffer[i] for i in range(min(MAX_BATCH, len(buffer)))]  # oldest first
            if post(cfg["url"], token, batch):
                for _ in batch:
                    buffer.popleft()
                last_flush, failures = time.monotonic(), 0
            else:
                failures += 1
                time.sleep(min(300.0, 2.0 * 2 ** failures) * random.uniform(1.0, 1.25))
                continue
        time.sleep(1)


if __name__ == "__main__":
    with open(sys.argv[1]) as fh:
        config = json.load(fh)
    run(config, os.environ["PULSE_INGEST_TOKEN"])
