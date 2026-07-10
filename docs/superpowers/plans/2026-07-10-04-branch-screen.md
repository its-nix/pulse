# PdM v0.1 — Plan 4: Branch Screen + Live Tier Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** PRD §4.1–§4.2 — the branch screen (מסך סניף): branch selector, central health ring + four system sub-scores, meta row, and the four operational charts — including the **live tier**: on-demand 2s telemetry over WebSocket (spec §4.1 "live streamer", generated, never persisted).

**Architecture:** Charts read the real-time continuous aggregates per the recorded window→view routing (14-day trend → `readings_hourly`; 6-month impedance → `readings_daily`; live 60s window → WebSocket stream straight from the signal model). WS auth rides the session cookie on the handshake; scope enforcement identical to REST (out-of-scope = 404-equivalent close). ECharts enters the frontend here.

**Tech Stack:** + `echarts` (frontend). Backend: FastAPI WebSocket (no new deps).

## Global Constraints

- **Scope guard (P3 final-review guardrail):** every branch-scoped endpoint/WS explicitly rejects out-of-scope `id` — same 404/close for nonexistent and out-of-scope; no reliance on `region_filter`-None defaults beyond national/executive roles.
- Chart windows/sources (recorded interface facts): vibration trend = 14 days from `readings_hourly` (avg per bucket) per compressor `vibration_rms` point; UPS impedance = 180 days from `readings_daily` bucketed monthly (avg); phase balance = latest tick values of `phase_load_l1..3` from raw `readings`; live chart = WS only.
- PRD §4.2 verbatim thresholds drawn on charts: vibration warning line 4.5 mm/s (dashed); phase load line 85%; UPS impedance replacement line = baseline×1.15 (baseline = equipment.baseline JSON `ups_impedance_baseline`, default 8.0) with warning tag when latest > baseline×1.15.
- Live stream: 2s cadence, values via `signal.value_at` at real `now` (consistent with persisted series), one JSON frame per tick: `{"ts": iso, "values": {"<point_id>": value, ...}}` covering the subscribed branch's points; frames not persisted.
- Phase current display mapping (documented derivation, PRD shows Amps): `phase_nominal_amps` per size — small 80, medium 125, large 160 (per phase); live "total current" = Σ_i (phase_load_i/100 × phase_nominal_amps). Served in branch summary meta so the frontend never hardcodes it.
- Hebrew labels verbatim where the PRD names them: chart titles "רעידות מדחס — מגמת 14 יום", "זרם רגעי — לוח ראשי (חי)", "איזון פאזות — עומס נוכחי", "עכבת סוללות UPS — 6 חודשים"; sub-score labels מיזוג אוויר | לוח חשמל ואיכות רשת | UPS וחשמל חירום | סביבה, מים ותאורה.
- Live chart: no entry animation, fixed y-axis range, 60s rolling window (PRD §4.2).
- All prior constraints bind.

---

### Task 1: Branch summary + charts API

**Files:** `backend/app/api/branch_detail.py`, wire in `main.py`, `backend/tests/test_branch_detail_api.py`

**Interfaces:**
- `GET /api/branches/{id}/summary` (auth, scope-guarded) →
  `{branch: {id,name,region,size,gateway_online,address}, health: {score,band,systems:{hvac:{score,band,open_critical,open_warning,open_trend},...}}, meta: {points: int, phase_nominal_amps: int, last_reading_ts: iso|null}, system_notes: {hvac: "תקין"|"במעקב"|"דורש טיפול", ...}}` (note = band-mapped Hebrew).
- `GET /api/branches/{id}/charts` (auth, scope-guarded) →
  `{vibration: [{equipment_label, points: [{bucket, value}...]}...], ups_impedance: [{equipment_label, baseline, replace_line, warn: bool, points: [{month, value}...]}...], phase_balance: {l1,l2,l3, ts}}` per the window/view routing in Global Constraints.
- Reuse `branch_scores(db, [id])` for health; one query per chart source; scope check identical to `branches.py` points endpoint (single predicate incl. region).
- Tests: national OK; regional in-region OK; regional out-of-region → 404 both endpoints; nonexistent id → 404; vibration series non-empty after a small backfill fixture (persist_fleet + backfill small windows); impedance months bucketed; phase_balance has 3 values; charts empty-readings case returns empty arrays (not 500).

Commit: `feat: branch summary and charts API`

---

### Task 2: WebSocket live tier

**Files:** `backend/app/api/live.py`, wire in `main.py`, `backend/tests/test_live_ws.py`

**Interfaces:**
- `WS /api/ws/branch/{id}`: handshake auth via `pdm_session` cookie (reuse `auth_svc.get_session_user` on the WS's cookies; reject/close code 4401 unauthenticated, 4404 out-of-scope/nonexistent — same close for both). On accept: loop every `settings.live_tick_seconds` (new setting, default 2): generate frame via `signal.batch_values` over the branch's points at `now`, send JSON per Global Constraints; exit cleanly on disconnect. Gateway-offline branches still stream (screen shows stale badge separately — PRD offline shows last data; simplest: stream continues, spec-conformant since live tier is presentation).
- Concurrency: each connection its own loop; DB session only during setup (load points once, then pure generation — no DB in the loop).
- Tests (Starlette `TestClient` websocket_connect, sync): authenticated national receives ≥2 frames with correct point-id keys and float values; unauthenticated → close 4401; regional out-of-region → 4404; frame cadence honored (with live_tick_seconds overridden to 0.05 in test via settings monkeypatch).

Commit: `feat: per-branch live telemetry over WebSocket`

---

### Task 3: Frontend — branch page skeleton (selector, health, meta)

**Files:** `frontend/src/branch/BranchPage.tsx`, `BranchSelector.tsx`, `SystemScores.tsx`, `frontend/src/api/types.ts` (extend), tests `frontend/src/branch/branch.test.tsx`; `npm install echarts` happens in Task 4.

**Interfaces:**
- Route `/branch` reads `?id=` (useSearchParams); no id → auto-select first branch from `GET /api/branches`. Selector = accessible `<select>` (dropdown per PRD §4.1) listing scoped branches (name + region), navigating to `?id=`.
- Top card: `HealthRing` (reuse) large with branch score; meta row: size label, points count, gateway status badge (מקוון/לא מקוון), last-update time; 4 sub-score tiles (Hebrew labels verbatim) each with score, band color, note.
- Fetch `/api/branches/{id}/summary` on id change; 404 → "סניף לא נמצא" state.
- Tests: renders summary data; selector navigates; 404 state; sub-score labels verbatim.

Commit: `feat: branch page skeleton — selector, health ring, system scores`

---

### Task 4: Frontend — static charts (ECharts)

**Files:** `frontend/src/branch/charts/VibrationChart.tsx`, `UpsImpedanceChart.tsx`, `PhaseBalanceChart.tsx`, shared `frontend/src/branch/charts/EChart.tsx` wrapper, tests

- `npm install echarts` (core only, tree-shaken imports: LineChart, BarChart, GridComponent, TooltipComponent, MarkLineComponent, CanvasRenderer).
- `EChart.tsx`: thin wrapper (init on mount, setOption on props change, resize observer, dispose on unmount).
- Vibration: line per compressor, 14d hourly, dashed markLine 4.5 + "סף אזהרה"; color per series band status.
- UPS impedance: line per UPS, monthly buckets, markLine at replace_line, warning tag rendered when warn.
- Phase balance: 3 horizontal bars L1/L2/L3, markLine 85%, bar red when >85.
- Fetch `/api/branches/{id}/charts` alongside summary; charts render RTL-friendly (yAxis position right where sensible; Hebrew titles verbatim).
- Tests: options-building functions are pure and unit-tested (extract `buildVibrationOption(data)` etc. and assert series counts, markLine values, red coloring rule); no canvas assertions needed.

Commit: `feat: branch operational charts (vibration, UPS impedance, phase balance)`

---

### Task 5: Frontend — live current chart + WS hook

**Files:** `frontend/src/branch/useLiveTelemetry.ts`, `frontend/src/branch/charts/LiveCurrentChart.tsx`, tests

- `useLiveTelemetry(branchId, phasePointIds)`: opens `ws(s)://<host>/api/ws/branch/{id}` (relative — Caddy proxies), maintains a 30-frame (60s) rolling buffer of `{ts, amps}` where amps = Σ(phase_load_i/100 × phase_nominal_amps) using point-id→parameter mapping from `/api/branches/{id}/points`; auto-reconnect with backoff (1s→5s cap) unless unmounted; exposes `{buffer, connected}`.
- `LiveCurrentChart`: area chart, fixed y-axis [0, 3×phase_nominal_amps], `animation: false`, 60s window, "חי" badge when connected / "מנותק — נתון אחרון" when not (PRD §1.3 offline behavior).
- Caddy note: WebSocket proxying works through the existing `reverse_proxy` (verify in smoke).
- Tests: mock WebSocket class (vi.stubGlobal): buffer accumulates and trims at 30; amps derivation correct for known frame; reconnect scheduled on close; badge state flips.

Commit: `feat: live current chart over WebSocket telemetry`

---

### Task 6: Smoke

Full stack (known port workaround w/ `!override` tag if 443 busy): provision per runbook (or reuse volume — reset if stale), login arik → overview chip click-path URL → `GET /branch?id=N` SPA route serves; `/api/branches/N/summary` + `/charts` return real backfilled series (vibration ≥ 10 hourly buckets; impedance months ≥ 2 with small-backfill windows adjusted — use BACKFILL_DAILY_DAYS=200 for month buckets); WS smoke via `uv run --with websockets python` client with the session cookie: ≥3 frames at ~2s cadence, values plausible vs catalog; regional user 4404 on out-of-region WS; teardown. Fix-and-commit anything broken; otherwise report-only.

---

## Self-Review

1. **Spec/PRD coverage:** §4.1 selector/ring/meta/sub-scores ✔ (T1/T3); §4.2 four charts with verbatim titles + thresholds ✔ (T1/T4/T5); live 2s tier ✔ (T2/T5, spec §4.1); offline last-data badge ✔ (T5); window→view routing per recorded facts ✔ (T1). Work-plan module (§4.3) is Plan 6 by design.
2. **Placeholder scan:** contracts carry exact shapes/strings/thresholds; amps mapping documented as a derivation choice (PRD shows A, catalog stores %).
3. **Type consistency:** summary.health reuses BranchScore shape; point-id keyed frames match MonitoringPoint ids; phase_nominal_amps flows from summary → live hook (no frontend constants).
