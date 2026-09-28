---
type: pattern
domain: engineering
tags: [ingest, replay, synthetic-data, public-demo]
author: Lior-Nis
created: 2026-09-28
status: draft
---

# Wall Clock Due Replay Self Heals A Live Feed

`synth.replay --speed realtime` sends each timestamp when the wall clock
reaches it, not "sleep one cadence after each send". Any stamps already in the
past are sent at once, in batches of up to 5,000 readings.

This gives a live synthetic feed with no extra state:
`while :; do python -m synth.replay --start now-24h --days 14 --speed realtime …; sleep 60; done`
under `restart: always` (the public demo's `replay` compose service).

- **First run:** seeds 24 h of history, then sends one set of readings a minute.
- **Restart:** re-sends the last 24 h. Ingest's first-write-wins `(ts, point_id)`
  key counts those readings as duplicates, fills any gap under 24 h, and the
  run goes on live. Checked locally: `accepted=0 duplicates=5000`, then `duplicates=764`.
- **Cost:** a restart begins a new storyline from healthy, so the chart steps
  back. Anchoring `--start` to a fixed cycle would avoid that, but the catch-up
  would then post readings older than the 48 h max age, which ingest rejects.
- Sleep-after-send pacing drifts by one request time per minute, and a past
  `--start` would lag forever.

Related: [[linear-trend-eta-lands-late-on-accelerating-bearing-wear]],
[[scoped-sim-writers-must-filter-point-source]].
