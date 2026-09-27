# Vendor-neutral data-ingestion interface — Design

**Status:** proposed, 2026-09-28. Design only; no code in this PR.
**Serves:** VISION.md (PR #18) Phase 1, "Build while waiting". Phase 0 says not to
build the *hardware adapter* until A-Unite names the hardware. This design
covers the interface and the synthetic replay that feeds it, which that rule
permits.
**Grounded in:** `backend/app/models/reading.py`, `backend/app/models/fleet.py`,
`backend/app/simulator/tick.py`, `backend/app/engine/rules.py`,
`backend/app/engine/forecast.py`, `backend/app/main.py`, `backend/app/api/demo.py`,
migrations `6fa6ab422cf5` / `258313843ffc`, `synth/synth/{compose,current,vibration,export}.py`,
ADR 0001/0002/0003, and the KB notes `mqtt-broker-choice-mosquitto-vs-emqx`,
`pulse-tech-stack-recommendations-vs-open-source-alternatives` and
`timescaledb-vs-influxdb-for-pulse`.

## 1. Goal and non-goals

**Goal.** Add one narrow, stable way for readings from outside the backend process
to reach the `readings` hypertable. It must be vendor-neutral: when A-Unite names
the hardware, the only new code should be a small adapter that translates the
vendor's format into this interface. The interface is proven now by replaying
`synth/` output through it, so tests exercise the same path real data will take.
Readings stay labeled by origin, so real and simulated data are never mixed up.

**First signal:** main-panel current (A, per phase) from one clamp-on sensor per
branch, as ADR 0003 describes. **Second:** compressor vibration RMS (mm/s).

**Non-goals.**
- No broker, queue or stream processor. `mqtt-broker-choice-mosquitto-vs-emqx`
  defers Mosquitto until sensors actually publish over MQTT, and ADR 0001 ruled
  out that class of infrastructure for now (§3 explains why).
- No raw waveform ingestion. MCSA sideband capture at kHz rates is the NILM track,
  which VISION.md puts on its "Not now" list. The interface carries scalars.
  §9 notes where waveforms would go later.
- No device fleet management, OTA updates or remote config. Device registration is
  a CLI command.
- No replacement of `app/simulator/`. The demo fleet keeps its in-process tick.
- No hardening beyond what the pilot needs (VISION.md, memory note): the demo takes
  synthetic data only, so a leaked demo token exposes nothing.

## 2. Today's readings path (what we plug into)

- `readings(ts timestamptz, point_id int, value float, quality smallint)`, with
  primary key `(ts, point_id)`. It is a hypertable with 1-day chunks, compression
  after **3 days** and retention of **14 days**. The continuous aggregates
  `readings_hourly` and `readings_daily` have a refresh window (`start_offset`) of
  3 days and 7 days respectively, with `materialized_only=false`.
- `run_tick` (`simulator/tick.py`) is the only live writer. It writes one row per
  point for each branch with `gateway_online=True`, using a multi-row
  `INSERT … ON CONFLICT DO NOTHING`. `backfill.py` seeds history. `api/demo.py:792`
  **deletes readings** for points touched by a scenario during a demo reset.
- `_run_tick_job` (`main.py`) runs `run_tick → evaluate_tick → sync_alerts →
  notify → dispatch → narrate`. `evaluate_tick` reads the latest reading per point
  in `(now − 90s, now]` (`rules._TICK_WINDOW_S = 90`). The forecaster reads
  `readings_hourly`.
- `should_start_scheduler()` is `simulator_enabled and env != test`. Turning the
  simulator off therefore also stops the rules, forecast, notification and
  snapshot jobs.
- Points are identified by an integer `monitoring_points.id`. Nothing outside the
  database knows these ids.

## 3. Approaches considered

| | Approach | For | Against |
|---|---|---|---|
| **A** | **HTTP batch ingest endpoint in the existing FastAPI app, plus a replay CLI** | No new service; same auth, logging and deploy; testable with the existing `httpx` test client; every hardware shape below reduces to "POST JSON" | The device side has to buffer and retry. The server can't push to devices, but nothing needs that. |
| B | Mosquitto broker + subscriber worker writing to TimescaleDB | Native fit for MQTT-only sensors; the KB already picked Mosquitto for when it's needed | A new service, TLS/ACL config and a second process to supervise and test. It solves a problem we don't have until the hardware turns out to be MQTT-only, and even then a bridge (§8b) works. |
| C | Adapters write straight to Postgres (a DB role per device) | Least code | A database port on the internet (or in the bank's network), vendor code coupled to our schema, and no per-reading validation or provenance check. The ICP security gatekeeper would reject it. |

**Recommendation: A.** It is the smallest seam that works, and B and C both reduce
to it: an MQTT bridge or a Modbus poller is just another HTTP client. Revisit B if
the hardware is MQTT-only **and** can't be bridged on site, or once more than
roughly 50 branches are sending (§10).

## 4. The interface

### 4.1 Endpoint

`POST /api/ingest/v1/readings`, with `Content-Type: application/json` and a body
of at most **1 MB / 5,000 readings**. The `v1` in the path is the contract
version. Breaking changes get `v2`, and the two run side by side until adapters
move over.

```json
{
  "sent_at": "2026-09-28T10:15:02.114Z",
  "readings": [
    {"point": "panel-main/current_l1", "ts": "2026-09-28T10:14:00Z", "value": 61.3, "unit": "A"},
    {"point": "panel-main/current_l2", "ts": "2026-09-28T10:14:00Z", "value": 58.9, "unit": "A"},
    {"point": "compressor-1/vibration_rms", "ts": "2026-09-28T10:14:00+03:00", "value": 2.41, "unit": "mm/s", "quality": 1}
  ]
}
```

| Field | Rule |
|---|---|
| `point` | A branch-relative **point key**, `<equipment-key>/<parameter>`, matched against a new unique `monitoring_points.external_key`. The branch comes from the token (§4.4), so a device can never address another branch's point. Adapters never see integer ids. |
| `ts` | RFC 3339 **with an explicit offset** (`Z` or `+03:00`). A timestamp without an offset is rejected, because an Israeli device might be sending local time. It is stored as UTC `timestamptz`. `ts` is the **time of measurement**, not the time the reading was sent. |
| `value` | A finite float. `NaN`/`Inf` are rejected. |
| `unit` | Must equal `monitoring_points.unit` exactly: `A`, `mm/s`, `°C`, `%`, `kW`. Unit conversion is the adapter's job, so the server holds one canonical unit per point and never guesses. A mismatch rejects that reading. |
| `quality` | Optional, default 0, and stored in the existing `readings.quality` column. `0` = good, `1` = the device flagged it as suspect (for example, a clamp saturating), `2` = interpolated or estimated by the gateway. The engine ignores it today. The field is there so the audit export can show it. |
| `sent_at` | The gateway's clock at send time. Used only to measure clock skew (§4.6). |

**Cadence.** The first two signals should get **one value per point per minute**
(a mean over the minute, or a sample taken once a minute), matching the tick
cadence the rule engine and hourly aggregates were tuned for. The server accepts
denser data (down to 1 per second per point) and does not downsample. Anything
denser than that is waveform data (§1 non-goals).

### 4.2 Response and error semantics

Readings are validated one at a time. **Valid readings are written even if others
in the batch fail.** One bad reading must not hold up a device's whole buffer.

- `200 {"accepted": n, "duplicates": d, "rejected": [{"index": i, "reason": "unknown_point"}]}`.
  The adapter treats a 200 as done, never retries it, and logs any rejects.
  Reason codes: `unknown_point`, `unit_mismatch`, `bad_ts`, `too_old`,
  `too_far_future`, `non_finite`, `source_mismatch`.
- `401`: missing, unknown or revoked token. Don't retry; alert a human.
- `413` / `422`: the batch is too large or the body isn't valid JSON. Don't retry
  the same body. Split it or fix the bug.
- `429` / `5xx` / network error: retry the **same body** with exponential backoff
  (2 s up to 5 min, with jitter). This is safe because ingest is idempotent (§4.3).

### 4.3 Idempotency and dedup

The existing primary key `(ts, point_id)` is the idempotency key. Ingest reuses
the `run_tick` insert unchanged (`ON CONFLICT (ts, point_id) DO NOTHING`, one
multi-row statement per chunk, with `rowcount` giving accepted vs duplicates). A
retried batch is a no-op, and batches don't need request ids. If the same key
arrives again with a different value, the **first write wins**. The duplicate is
counted and logged, not overwritten, because a stored reading is evidence and
must not change silently.

### 4.4 Device/gateway auth

A new table, `ingest_tokens(id, branch_id FK, name, source, token_hash, created_at,
revoked_at, last_seen_at, last_skew_s)`. The token is a random 32-byte bearer
secret sent as `Authorization: Bearer pulse_ingest_<…>`, and only its SHA-256 is
stored. This is the same pattern as sessions (`core/security.hash_token`,
`models/user.py`).

- **One token per gateway, scoped to one branch.** Issuing and revoking use a CLI
  (`python -m app.ingest.cli issue --branch <id> --name "aunite-gw-1" --source device`).
  The CLI prints the token once. Issuing and revoking are audit-logged. There is
  no UI for this.
- Tokens are not user sessions and give no read access. They are rate-limited per
  token with the existing `core/ratelimit.py`.
- TLS comes from Caddy, as it does today. Mutual TLS or an IP allowlist is a
  pilot-instance decision for the bank's security team, not something to build
  now (open question 5).

### 4.5 Batching, late and out-of-order data

- Adapters buffer on disk or in memory and flush **every 60 s or at 1,000
  readings**, whichever comes first. After an outage they send the backlog oldest
  first, in chunks of 5,000 or fewer.
- Order doesn't matter to the database. The primary key and the aggregates are
  indifferent to arrival order.
- **Max age: 48 h** (`ingest_max_age_hours`). Older readings are rejected with
  `too_old`. Two reasons: chunks are compressed after 3 days, and inserting into
  compressed chunks is slow and version-dependent; and `readings_hourly`'s refresh
  window is 3 days, so a bucket that has already been materialized and is older
  than that would never pick up the late rows. 48 h stays safely inside both. A
  longer outage leaves a gap. That is honest, and it is the right thing for an
  evidence store.
- **Rules only see "now".** `evaluate_tick` only looks at `(now − 90s, now]`, so a
  backlog that arrives late is stored and charted, and feeds the forecast through
  `readings_hourly`, but threshold rules never fire on it. That is correct: rules
  describe current state, and alerting on a breach that happened 6 hours ago as if
  it were live would mislead. Normal batches arrive up to 60 s after measurement,
  plus network time, which would sometimes miss a 90 s window. So ingest-fed
  points get a wider rule window, `ingest_rule_window_s = 180`. That is a one-line
  change in `_latest_readings_stmt`, which already takes the latest reading per
  point.

### 4.6 Clock skew

`sent_at` is compared with server time on every request. The latest difference is
stored in `ingest_tokens.last_skew_s` and logged when |skew| > 30 s. Readings with
`ts > server_now + 5 min` are rejected as `too_far_future`. The server **does not
correct timestamps**: silently shifting evidence is worse than rejecting it, and
adapters are required to run NTP (§8). A gateway with no reliable clock
timestamps each reading at receipt on its own NTP-synced host. That is fine for
one-minute data.

## 5. Provenance: real vs synthetic

The rule is **each monitoring point has exactly one kind of writer, and that never
changes.**

- Add `monitoring_points.source` (enum `sim | replay | device`, not null, default
  `sim`). Existing points become `sim` through the migration default.
  - `sim`: written only by `run_tick` and `backfill`.
  - `replay`: written only through ingest with a `replay`-source token (the synth
    replay CLI).
  - `device`: written only through ingest with a `device`-source token.
- Ingest rejects any reading whose point's `source` doesn't match its token's
  `source` (`source_mismatch`). `run_tick` and `backfill` add
  `WHERE monitoring_points.source = 'sim'`.
- **Changing a point's source is not allowed.** When a real clamp replaces a
  simulated signal, the operator creates a **new** point with `source = device`
  and retires the old one. Because of this, provenance doesn't need a per-row
  column on the compressed hypertable. `point_id` already identifies where every
  row came from, and the audit export joins through it.
- `api/demo.py:792` (demo reset) and any future delete of readings must filter to
  `source = 'sim'`. That delete is the one existing code path that could destroy
  real evidence, so it gets a regression test.
- **Instance guard:** a new setting `ingest_allowed_sources`. The public demo sets
  it to `replay` (the default), so a `device` token cannot even be issued on the
  demo VPS, and the CLI refuses. The pilot instance sets it to `device`, and also
  `replay` on staging. That enforces "the public demo is synthetic-only" in code,
  not just by convention.
- **UI:** the branch API exposes each branch's data mode, derived from its points'
  sources: `simulated`, `replay`, `live` or `mixed`. The situation view shows a
  badge for any branch that isn't live. Audit exports print the source for each
  row. Copy is decided at build time, and the ICP persona agents can review it.
- **Liveness for real branches:** `Branch.gateway_online` is a manual or scenario
  flag today. For branches with ingest points, a job that runs every 5 minutes
  sets it from `max(ingest_tokens.last_seen_at)`: offline after 10 minutes with no
  accepted reading. That also gives pilot success criterion 1 ("data arrives
  continuously") a number to track from week one.
- **Scheduler decoupling:** split `should_start_scheduler()` so that
  `simulator_enabled=False` (the pilot instance) turns off `run_tick` **only**,
  and rules, forecast, notifications and snapshots keep running. Today turning the
  simulator off turns everything off.

## 6. Where it plugs in: the change list

New code:
1. `app/ingest/schema.py`: Pydantic request/response models (§4.1–4.2).
2. `app/ingest/service.py`: resolve token, resolve point keys (one query per
   batch), validate, insert, record `last_seen_at`/skew. The insert helper is
   pulled out of `simulator/tick.py` into a shared `insert_readings(rows) ->
   (accepted, duplicates)` so both writers use the same code.
3. `app/api/ingest.py`: the router, mounted in `main.py`.
4. `app/ingest/cli.py`: `issue`, `revoke`, `list` tokens; `map-point` sets
   `external_key` and creates a `replay` or `device` point on an existing
   equipment.

Changes:
5. Migration: `monitoring_points.source`, `monitoring_points.external_key`
   (unique, nullable), `ingest_tokens`. No change to `readings`.
6. Catalog: new parameters `panel_current_l1..l3` (`A`) on a new `panel-main`
   equipment kind, plus `vibration_rms` (which already exists). The PRD §9.2 phase
   rules work in `%` load (`phase_load_l*`, `seed_thresholds.py`). Ingest derives
   `phase_load_lN = current_lN / baseline["rated_current_a"] × 100` into a
   sibling point with the same source, so the existing overload and imbalance
   rules fire on real data without any engine change. That derivation is one
   table-driven function in `service.py`, not in the adapter, because the rated
   current is site configuration, not a vendor detail. (Open question 2.)
7. `simulator/tick.py`, `simulator/backfill.py`, `api/demo.py` get the
   source filters from §5. `engine/rules.py` gets the per-source rule window
   (§4.5). `main.py` gets the scheduler split (§5).

Nothing changes in `forecast.py`, `scoring/`, `situation/` or the continuous
aggregates. They read by `point_id` and don't care who wrote the row.

## 7. The synth replay tool

`synth/synth/replay.py`, run as `uv run python -m synth.replay …` from `synth/`.
It is the **first adapter**, and it follows the same contract as §8. `synth` still
does not import `backend` (per the synth spec §1). It only speaks HTTP, using
`urllib.request` from the standard library, so no new dependency.

```
python -m synth.replay --url https://…/api/ingest/v1/readings --token $PULSE_INGEST_TOKEN \
  --instance compressor-00003 --seed 3 --start 2026-09-01T00:00Z --days 14 \
  --cadence 60 --speed max|realtime|<x> --equipment-key compressor-1 \
  [--out batches.jsonl]   # dry-run: write the exact request bodies instead of POSTing
```

- **Time mapping.** `ts = start + t_days`. synth is indexed by `t_days`, which is
  pure and deterministic. `--speed max` sends history as fast as the server
  accepts it, subject to the 48 h max age, so `--start` must be within 48 h unless
  it is run against a test server with a relaxed limit. `--speed realtime` sends
  one batch per minute, like a live gateway, and is the mode the demo uses for a
  live replay branch.
- **Signals.**
  - `vibration_rms` comes from `vibration.vibration_rms_at(instance, t_days)`.
  - `current_l1..l3` is the RMS of `compose.compose_aggregate(instance,
    t_days).aggregate_current`, which is what a clamp-on true-RMS meter reports.
    It is written as three identical phases, plus a small deterministic per-phase
    offset, because synth models only one phase.

  These are exactly the two first targets, generated physics-first, so replay
  data carries ADR 0003's ground truth.
- **Labels stay out of the payload.** `labels.labels_at` is written only to the
  `--out` sidecar, as `{ts, fault_type, severity, rul_days}`. A test can then
  check that an engine finding matches the ground truth without the interface
  ever carrying labels that real devices can't supply.
- It exercises every behavior §8 requires of adapters: buffering, retrying on 5xx,
  treating 200-with-rejects as final, and converting timestamps to UTC.

## 8. Adapter contract for future hardware

An adapter is **any program that ends in `POST /api/ingest/v1/readings`**. It must:

1. Map vendor channels to point keys in one static config file, with no logic.
2. Convert values to the point's canonical unit.
3. Stamp `ts` at measurement time, in UTC, on an NTP-synced clock.
4. Buffer up to 48 h, flush every 60 s or at 1,000 readings, and retry
   429/5xx/network errors with backoff. Never retry a 200 or a 4xx.
5. Keep the token in a file or environment variable, never in code.

A reference skeleton of about 80 lines (`adapters/_template/`) is written once,
alongside the replay tool, and each vendor adapter copies it. Three plausible
shapes:

**(a) Vendor gateway that can push HTTP** (common for commercial clamp-on CT
systems). The best case: either the gateway's own "HTTP webhook" output is
pointed straight at us, or a stateless translator of about 50 lines runs as a
FastAPI route on the same backend (`/api/ingest/v1/vendor/<name>`), reshapes the
vendor JSON and calls `service.ingest()` directly. Adapter code: the mapping plus
the reshape.

**(b) Device that can only publish over MQTT.** No broker on our VPS. On site, the
device publishes to the Mosquitto instance built into the gateway or a small
on-site box (A-Unite's LAN), and a bridge of about 60 lines using `paho-mqtt`
subscribes, maps topics to point keys, buffers and POSTs. If there's no on-site
box, that is when approach B is reconsidered: Mosquitto on the VPS, with the same
bridge running server-side. Either way the bridge is the adapter, and ingest
itself doesn't change.

**(c) Modbus meter polled by an edge script** (a DIN-rail power meter with
per-phase current registers). A Raspberry Pi or the gateway runs a script of
about 70 lines using `pymodbus`: read the holding registers every 60 s, scale
them (for example `raw × 0.01 → A`, a per-meter register map in config), stamp
`ts`, buffer, POST. It is the same skeleton as the replay tool. BACnet/IP (for
example, if the building's BMS exposes the vibration sensor) takes the same shape
with `BAC0` in place of `pymodbus`.

Adapters run **at the edge, owned by us but installed by A-Unite**, except for
shape (a)'s server-side translator. That keeps vendor quirks out of the engine
and makes each adapter something you can throw away.

## 9. Error handling and operations

- Every ingest call logs one line with the token name, accepted, duplicates and
  rejected by reason, and skew. It uses the same `logger.info` style as the tick
  summary in `main.py`, and Grafana (already deployed) can chart ingest rates
  from the `readings` counts.
- An unknown point key is the most likely failure during installation (a typo in
  the mapping). The response names the key so the installer sees it immediately.
- If the database is down, return 503 and let the adapter's buffer absorb it.
  The server never buffers.
- The payload is too small to validate strictly. Pydantic rejects unknown
  top-level fields so contract drift shows up.
- **Future waveforms:** a separate endpoint, `POST /api/ingest/v1/captures`,
  would take one binary blob per capture and write it to object storage or a
  bytea table, not `readings`. That comes later (VISION "Not now"). The only
  point of reserving the name is so `v1/readings` never grows arrays.

## 10. Capacity sanity check

Pilot: 2 branches × (3 current + 3 derived % + 1 vibration) at 1/min comes to
about 20k rows/day. Rollout at 200 branches is about 2M rows/day, compared with
roughly 9.4M rows/day (about 6.5k per tick × 1440) that `run_tick` already writes
on the demo VPS. At 60 s batches, 200 branches is about 3 requests/s. Ingest is
nowhere near the constraint. What will need raising for the pilot is the 14-day
raw retention (open question 4).

## 11. Testing strategy

- **Unit (backend):** the schema rejects naive `ts`, NaN, unknown fields; the
  service validates per reading (every reason code); the unit and source
  mismatches; the 48 h / +5 min bounds; the phase-load derivation.
- **Integration (backend, pytest + TimescaleDB like today):** POST → rows in
  `readings`; posting the same body twice gives `accepted=0, duplicates=n`; a
  revoked token gets 401; a `device` token on an instance with
  `ingest_allowed_sources=replay` can't be issued; `run_tick` never writes a
  non-`sim` point; **demo reset never deletes non-`sim` readings**; the
  scheduler split keeps rules running with the simulator off.
- **Contract fixture:** `synth.replay --out` generates
  `backend/tests/fixtures/ingest/compressor_bearing_14d.jsonl` (request bodies plus
  the labels sidecar), which is committed. A backend test posts it against a
  fixed clock and asserts that the vibration trend finding opens and that its ETA
  falls within a tolerance of the sidecar's `rul_days`. That proves the whole
  path, synth → ingest → readings → forecast → alert, with neither package
  importing the other. Regenerating the fixture is a documented one-liner.
- **synth side:** `tests/test_replay.py` covers the time mapping, batching, retry
  on a stubbed 503, and that no label fields leak into request bodies.
- **Adapters:** each vendor adapter gets a test that replays a captured vendor
  sample (a JSON, MQTT or register dump) into the expected request bodies. No
  hardware in CI.

## 12. Build order (for the plan, once approved)

1. Migration + `source`/`external_key` + source filters + demo-reset guard (the
   safety net first).
2. Shared `insert_readings`, the ingest endpoint, the token CLI.
3. The synth replay tool + contract fixture + end-to-end test.
4. The scheduler split + the derived `gateway_online`.
5. One `replay` branch live on the public demo, visibly labeled, fed in realtime
   mode. This shows the interface to A-Unite in the Phase 0 meeting.

About 5 working days. The adapter itself waits for A-Unite's answer.

## 13. Open questions (Lior / A-Unite)

1. **Hardware:** what exactly will A-Unite install for panel current: vendor,
   model, and whether it has one CT or three per phase? Does it push (HTTP/MQTT)
   or get polled (Modbus)? What's on site to run an edge script (their gateway,
   or a Pi we supply)?
2. **Rated current per panel:** can A-Unite supply the main breaker rating for
   each branch, so the %-load rules work? Without it, current is charted but the
   overload and imbalance rules stay silent.
3. **Compressor vibration sensor:** does the PRD's dedicated sensor exist at the
   pilot branches, or does A-Unite add one? If it's through the BMS, that means
   BACnet.
4. **Retention for the pilot:** 14 days of raw data is a demo setting. Should raw
   data be kept for the full 3-month pilot (and longer, as audit evidence)? That
   is roughly 2M rows at pilot scale, which is trivial.
5. **Network path from the branch:** can gateways reach a public HTTPS endpoint
   from a bank branch at all, or does the bank require a VPN, IP allowlist or
   mutual TLS? This is the bank security team's call. It may decide between
   shapes (a), (b) and (c).
6. **Cadence:** is one value per minute acceptable to A-Unite's hardware and data
   plan (cellular?), or does it only report every 5 or 15 minutes? If it's
   coarser, the rule window and forecast minimums need a second look.
7. **Demo replay branch:** is Lior OK showing a clearly labeled "replay" branch on
   the public demo, or should replay stay in tests and staging only?
