# Vendor-neutral data-ingestion interface — Design

**Status:** proposed, 2026-09-28. Design only. **Serves:** VISION.md (PR #18)
Phase 1 "Build while waiting". The *hardware adapter* still waits for A-Unite
(Phase 0); this covers the interface and the synthetic replay that feeds it.
**Grounded in:** the `backend/app` files cited inline, migrations `6fa6ab422cf5`
and `258313843ffc`, `synth/synth/`, ADRs 0001–0003, and the KB notes
`mqtt-broker-choice-mosquitto-vs-emqx` and `pulse-tech-stack-recommendations-…`.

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
- No device fleet management, OTA or remote config (registration is a CLI
  command), and no replacement of `app/simulator/`.
- No hardening beyond what the pilot needs (VISION.md "Not now"): the demo takes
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
- `should_start_scheduler()` is `simulator_enabled and env != test`, so turning
  the simulator off also stops rules, forecast, notifications and snapshots.
- Points are keyed by `monitoring_points.id`, which nothing outside the DB knows.

## 3. Approaches considered

| | Approach | For | Against |
|---|---|---|---|
| **A** | **HTTP batch ingest endpoint in the existing FastAPI app, plus a replay CLI** | No new service; same auth, logging and deploy; testable with the existing `httpx` test client; every hardware shape below reduces to "POST JSON" | The device side has to buffer and retry. The server can't push to devices, but nothing needs that. |
| B | Mosquitto broker + subscriber worker writing to TimescaleDB | Native fit for MQTT-only sensors; the KB already picked Mosquitto for when it's needed | A new service, TLS/ACL config and a second process to supervise and test. It solves a problem we don't have until the hardware turns out to be MQTT-only, and even then a bridge (§8b) works. |
| C | Adapters write straight to Postgres (a DB role per device) | Least code | A database port on the internet (or in the bank's network), vendor code coupled to our schema, and no per-reading validation or provenance check. The ICP security gatekeeper would reject it. |

**Recommendation: A.** It is the smallest seam that works, and B and C both reduce
to it: an MQTT bridge or a Modbus poller is just another HTTP client. Revisit B only if
the hardware is MQTT-only **and** can't be bridged on site (§8b). Throughput is
not a reason at rollout scale (§10).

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

**Cadence.** **One value per point per minute** (a minute mean or a sample), the
tick cadence the rules and hourly aggregates were tuned for. The server accepts
up to 1/s per point and does not downsample; anything denser is waveform (§1).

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

- **One token per gateway, scoped to one branch**, issued and revoked by CLI
  (`python -m app.ingest.cli issue --branch <id> --name aunite-gw-1 --source
  device`), printed once, audit-logged. No UI. Tokens grant no read access and
  are rate-limited per token with the existing `core/ratelimit.py`.
- TLS comes from Caddy, as it does today. Mutual TLS or an IP allowlist is a
  pilot-instance decision for the bank's security team, not something to build
  now (open question 5).

### 4.5 Batching, late and out-of-order data

- Adapters flush **every 60 s or at 1,000 readings**. After an outage they send
  the backlog oldest first, in chunks of 5,000 or fewer. Arrival order doesn't
  matter to the primary key or the aggregates.
- **Max age: 48 h** (`ingest_max_age_hours`); older readings get `too_old`.
  Chunks compress after 3 days (inserting into them is slow and
  version-dependent), and `readings_hourly` only refreshes the last 3 days, so an
  older late row would never reach an already-materialized bucket. 48 h stays
  inside both. A longer outage leaves an honest gap, which is right for an
  evidence store.
- **Rules only see "now".** `evaluate_tick` reads `(now − 90s, now]`, so a late
  backlog is stored, charted and fed to the forecast through `readings_hourly`,
  but never fires threshold rules. That is correct: alerting on a 6-hour-old
  breach as if it were live would mislead. A normal 60 s batch plus network time
  can miss a 90 s window, though, so ingest-fed points get
  `ingest_rule_window_s = 180`, a one-line change in `_latest_readings_stmt`.

### 4.6 Clock skew

Each request's `sent_at − server_now` is stored in `ingest_tokens.last_skew_s`
and logged above 30 s. `ts > server_now + 5 min` is rejected (`too_far_future`).
The server **never corrects timestamps** (silently shifting evidence is worse than
rejecting it); adapters must run NTP (§8), and a device with no clock is stamped
at receipt by its NTP-synced edge host, which is fine for one-minute data.

## 5. Provenance: real vs synthetic

The rule is **each monitoring point has exactly one kind of writer, and that never
changes.**

- Add `monitoring_points.source` (enum `sim | replay | device`, not null, default
  `sim`, so existing points become `sim`). `sim` points are written only by
  `run_tick`/`backfill`, which add `WHERE source = 'sim'`. `replay` and `device`
  points are written only through ingest, by a token of the same source; any
  other combination is rejected as `source_mismatch`.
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
- **UI:** the branch API exposes a data mode derived from its points (`simulated`,
  `replay`, `live`, `mixed`); the situation view badges any non-live branch, and
  audit exports print each row's source.
- **Liveness:** for branches with ingest points, a 5-minute job sets
  `Branch.gateway_online` (today a manual/scenario flag) from
  `max(ingest_tokens.last_seen_at)`, offline after 10 silent minutes. That gives
  pilot success criterion 1 a number from week one.
- **Scheduler split:** `simulator_enabled=False` (the pilot instance) turns off
  `run_tick` **only**; rules, forecast, notifications and snapshots keep running.

## 6. Where it plugs in: the change list

New: `app/ingest/schema.py` (Pydantic models, §4.1–4.2); `app/ingest/service.py`
(resolve token and point keys in one query per batch, validate, insert, record
`last_seen_at`/skew); `app/api/ingest.py` (router, mounted in `main.py`);
`app/ingest/cli.py` (`issue`/`revoke`/`list` tokens, and `map-point`, which
creates a `replay` or `device` point with its `external_key`). The insert in
`simulator/tick.py` moves into a shared `insert_readings(rows) -> (accepted,
duplicates)` used by both writers.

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

- **Time mapping.** `ts = start + t_days` (synth is pure in `t_days`). `--speed
  max` sends history as fast as accepted, within the 48 h max age (tests relax
  it); `--speed realtime` sends one batch a minute like a live gateway, for a demo
  replay branch.
- **Signals**, exactly the two first targets, physics-first per ADR 0003:
  `vibration_rms` from `vibration.vibration_rms_at`, and `current_l1..l3` as the
  RMS of `compose.compose_aggregate(...).aggregate_current` (what a true-RMS
  clamp reports), with a small deterministic per-phase offset because synth
  models one phase.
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

A reference skeleton of about 80 lines (`adapters/_template/`) is written with the
replay tool; each vendor adapter copies it. Three plausible shapes:

**(a) Vendor gateway that can push HTTP** (common for commercial clamp-on CT
systems). The best case: either the gateway's own "HTTP webhook" output is
pointed straight at us, or a stateless translator of about 50 lines runs as a
FastAPI route on the same backend (`/api/ingest/v1/vendor/<name>`), reshapes the
vendor JSON and calls `service.ingest()` directly. Adapter code: the mapping plus
the reshape.

**(b) Device that can only publish over MQTT.** No broker on our VPS. The device
publishes to a broker on site (built into the gateway, or Mosquitto on a small box
on A-Unite's LAN); a `paho-mqtt` bridge of about 60 lines subscribes, maps topics
to point keys, buffers and POSTs. With no on-site box, approach B comes back:
Mosquitto on the VPS, the same bridge server-side. Ingest doesn't change.

**(c) Modbus meter polled by an edge script** (a DIN-rail meter with per-phase
current registers). A Pi or the gateway runs ~70 lines of `pymodbus`: read the
registers every 60 s, scale them from a per-meter register map (e.g. `raw × 0.01
→ A`), stamp `ts`, buffer, POST. BACnet/IP (say, a BMS exposing the vibration
sensor) is the same shape with `BAC0`.

Adapters run **at the edge, owned by us, installed by A-Unite** (except (a)'s
server-side translator), keeping vendor quirks out of the engine and each adapter
disposable.

## 9. Error handling and operations

- One log line per ingest call: token name, accepted, duplicates, rejected by
  reason, and skew. Same style as the tick summary in `main.py`. Grafana (already
  deployed) charts ingest rates from `readings`.
- A typo in the point mapping (`unknown_point`) is the likely failure during
  installation, so the response names the offending key.
- Database down: return 503. The adapter's buffer absorbs it, and the server
  never buffers. Pydantic rejects unknown fields, so contract drift fails loudly.
- Waveforms, when they come, get their own `POST /api/ingest/v1/captures` (a
  blob store, not `readings`). The name is reserved so `v1/readings` never grows
  arrays.

## 10. Capacity sanity check

Pilot: 2 branches × (3 current + 3 derived % + 1 vibration) at 1/min comes to
about 20k rows/day. Rollout at 200 branches is about 2M rows/day, compared with
roughly 9.4M rows/day (about 6.5k per tick × 1440) that `run_tick` already writes
on the demo VPS. At 60 s batches, 200 branches is about 3 requests/s. Ingest is
nowhere near the constraint. What will need raising for the pilot is the 14-day
raw retention (open question 4).

## 11. Testing strategy

- **Unit (backend):** every reject reason code, naive `ts`, unknown fields, the
  48 h / +5 min bounds, the phase-load derivation.
- **Integration (backend, pytest + TimescaleDB like today):** POST → rows in
  `readings`; posting the same body twice gives `accepted=0, duplicates=n`; a
  revoked token gets 401; a `device` token on an instance with
  `ingest_allowed_sources=replay` can't be issued; `run_tick` never writes a
  non-`sim` point; **demo reset never deletes non-`sim` readings**; the
  scheduler split keeps rules running with the simulator off.
- **Contract fixture:** `synth.replay --out` generates the committed
  `backend/tests/fixtures/ingest/compressor_bearing_14d.jsonl` (bodies plus the
  labels sidecar). A backend test posts it at a fixed clock and asserts the
  vibration trend finding opens with an ETA within tolerance of the sidecar's
  `rul_days`: synth → ingest → readings → forecast → alert, with neither package
  importing the other.
- **synth side:** `tests/test_replay.py` covers the time mapping, batching, retry
  on a stubbed 503, and that no label fields leak into request bodies.
- **Adapters:** each one is tested by turning a captured vendor sample into the
  expected request bodies. No hardware in CI.

## 12. Build order (for the plan, once approved)

(1) the migration, source filters and demo-reset guard, so the safety net comes
first; (2) the shared `insert_readings`, the endpoint and the token CLI; (3) the
replay tool, the contract fixture and the end-to-end test; (4) the scheduler split
and the derived `gateway_online`; (5) one clearly labeled `replay` branch on the
public demo in realtime mode, to show A-Unite. About 5 working days. The hardware
adapter waits for A-Unite's answer.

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
4. **Retention for the pilot:** 14 days raw is a demo setting. Keep raw data for
   the whole 3-month pilot and beyond, as audit evidence? (~2M rows; trivial.)
5. **Network path from the branch:** can gateways reach a public HTTPS endpoint
   from a bank branch at all, or does the bank require a VPN, IP allowlist or
   mutual TLS? This is the bank security team's call. It may decide between
   shapes (a), (b) and (c).
6. **Cadence:** is one value per minute acceptable to A-Unite's hardware and data
   plan (cellular?), or does it only report every 5 or 15 minutes? If it's
   coarser, the rule window and forecast minimums need a second look.
7. ~~**Demo replay branch:** is Lior OK showing a clearly labeled "replay" branch on
   the public demo, or should replay stay in tests and staging only?~~
   **Resolved 2026-09-28 (Lior): yes.** One labelled replay branch, and no
   per-branch "simulated" badges, just one "all data is simulated" line. Shipped
   in #27.
