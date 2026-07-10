# PdM v0.1 — Plan 5: Engine + Alerts + Notifications Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The deterministic core goes live (spec §4.2, ADR 0002): tunable §9.2 thresholds, the rule evaluator + trend forecaster producing Findings, Alerts with the PRD §5 lifecycle and LLM narration (OpenCode API), and the full §6 notification matrix (in-app toasts over WS, real Web Push, SMS/email → Channel Outbox, dedup/quiet-hours/escalation/mute) — plus the alerts-center screen and the mandated branch-page background sync.

**Architecture:** Engine runs as a post-tick hook inside the existing scheduler cadence (evaluate the minute's readings → open/close Findings → materialize/refresh Alerts → route notifications). Forecaster runs on a slower cadence (per 10 min) over `readings_hourly`. LLM narrates once per alert, cached in the row, templated fallback. Notification WS channel is revocation-aware (P4 mandate — re-auth every 60s in-stream).

## Global Constraints (decisions already recorded — binding)

- **Severity mapping (P3 decision):** rule finding at critical threshold → Alert `critical`; rule at warning threshold → Alert `warning`; trend finding → Alert `warning`; info-class rules (PRD §9.2 last row, off-hours HVAC) → `FindingSeverity.INFO` (new enum value) with `DEDUCTIONS[info] = 0` → Alert `info`. Alert severities: `critical | warning | info` (PRD §6.1).
- **Thresholds seeded verbatim from PRD §9.2** (defaults; per-equipment overrides tunable by national manager only, changes audit-logged): vibration 4.5/7.1 · phase load 85/95 (+imbalance>20% between phases → warning) · THD 5/8 · panel temp 60/75 · UPS impedance vs baseline +15%/+25% · UPS battery temp 35/38 · comms humidity 65/75 (flood sensor >0 → immediate critical) · comms temp 27/32 · off-hours HVAC >1h/day → info.
- **Hysteresis:** close a rule finding only when the value drops below threshold − 5% of threshold (prevents flapping).
- **Alert lifecycle (PRD §5.2):** `open → service_call_created → closed` — Plan 5 implements `open` and `closed`(auto-close when finding closes, keeping narration); `service_call_created` transition lands in Plan 6 with WorkOrders.
- **Dedup (PRD §6.2):** same equipment + same parameter + same severity within 1h → increment `repeat_count`, refresh `last_seen_at`, no new alert.
- **Quiet hours 22:00–06:30 Israel time:** warning/info deliveries suppressed (queued to outbox digest), critical always delivered. **Escalation:** critical unacknowledged 2h → re-push + notify national manager (scheduler job). **Mute:** per-equipment, ≤7 days, mandatory reason, visible to all, audit-logged; muted equipment's alerts still created but not delivered.
- **Routing matrix (PRD §6.1)** by severity×role exactly as tabled; SMS/email render to `OutboxMessage`; in-app toast + Web Push are real. Every delivery → `NotificationDelivery` row.
- **LLM:** `LLMProvider` interface; OpenCode implementation (OpenAI-compatible chat completions; env `OPENCODE_API_KEY`, `OPENCODE_BASE_URL`, `OPENCODE_MODEL`); narration = Hebrew explanation (2–3 sentences: what measured, deviation, probability+horizon) + one recommended action; structured JSON out, validated, one retry; fallback = deterministic Hebrew templates per finding kind/parameter. Narration NEVER decides alert existence (ADR 0002). No key → fallback silently (demo must not require the key).
- **Forecaster:** per degradation parameter (vibration_rms, ups_impedance, panel_temp) rolling OLS over trailing 7d of `readings_hourly` per point; trend finding requires R²≥0.6, slope>0, and projected critical-threshold crossing within 30 days; `details` = {slope/hr, eta_iso, confidence=R², threshold}. Runs every 10 min (scheduler), skips warp-tagged equipment (Plan 7 hooks).
- **Notification WS `/api/ws/notifications`:** session cookie handshake + **re-validate session every 60s in-loop** (P4 mandate); pushes alert events for the user's scope (region-filtered).
- **Branch page 60s background sync (P4 mandate):** summary+charts refetch on 60s interval keeping last-good data on failure.
- **UAT §11.2 target:** threshold crossing → toast within 10s (tick 60s + engine hook immediate + WS push ⇒ satisfied on the tick that crosses).
- All prior constraints bind (frozen enums/keys, scope guards, conventional commits, enum-drop-in-downgrade, measured evidence).

---

### Task 1: ThresholdConfig + FindingSeverity.INFO + Alert model (migrations)

`backend/app/models/threshold.py`: `ThresholdConfig(id, parameter str unique-with-equipment_id-null, equipment_id FK nullable(=default row when null), warning float|null, critical float|null, extra JSONB (imbalance_pct, off_hours_max_h...), updated_by, updated_at)`. Seeder `python -m app.engine.seed_thresholds` (idempotent) inserts §9.2 defaults (parameter-level, equipment_id NULL).
`backend/app/models/alert.py`: `Alert(id, finding_id FK unique, branch_id FK index, equipment_id FK, severity AlertSeverity(critical|warning|info), status AlertStatus(open|service_call_created|closed) index, title str, explanation text|null, recommended_action text|null, narration_source str(llm|template), repeat_count int default 1, opened_at, last_seen_at, acknowledged_at|null, closed_at|null)`. Migration adds `info` to `finding_severity` enum (ALTER TYPE ADD VALUE — autocommit block; downgrade documented as irreversible-safe no-op with comment). `DEDUCTIONS[FindingSeverity.INFO] = 0` in scoring. Tests: models roundtrip; scoring unaffected by info findings; threshold seeder idempotent + values verbatim.

### Task 2: Rule evaluator

`backend/app/engine/rules.py`: `async def evaluate_tick(db, *, now) -> RuleOutcome` — loads effective thresholds (override-else-default), evaluates the minute's readings (join to points/equipment), simple >threshold rules + compound: phase imbalance (max−min spread >20% among l1..3 of a panel → warning), flood value>0 → critical immediate, off-hours HVAC (hvac_runtime>0.5 outside 06:30–22:00 Israel accumulated >1h/day → info, one finding/day/equipment). Opens Findings (kind=rule, severity per crossed level; upgrade warning→critical in place by closing+reopening), closes with hysteresis. Wired as post-tick hook in the scheduler job (same session/loop, after run_tick). Deterministic tests with hand-inserted readings: open/upgrade/close/hysteresis/compound/flood/off-hours paths.

### Task 3: Trend forecaster

`backend/app/engine/forecast.py`: per Global Constraints; numpy polyfit over (hours, avg_value) from readings_hourly trailing 7d; guards; open/refresh trend Findings (`details` schema exact); close when trend no longer significant. Scheduler job every `forecast_minutes: int = 10`. Tests: synthetic ramp in readings_hourly (insert directly) → finding with sane ETA; flat data → none; R² guard; closing behavior.

### Task 4: Alert manager + engine wiring

`backend/app/engine/alerts.py`: `sync_alerts(db, now)` — new Findings → Alerts (severity map), dedup window per Global Constraints, auto-close when finding closes, title Hebrew per parameter (e.g. "עליית רעידות במדחס — חריגה מסף"), placeholder explanation until narration (Task 5) fills it. `AuditLog` rows for open/close. Update overview API: `recent_alerts` = 4 latest open (id, branch_name, title, severity, opened_at) + `open_critical/warning` KPIs now count ALERTS not raw findings? — NO: KPIs stay finding-based (scoring); recent_alerts is alert-based. Alerts tab badge count endpoint folded into alerts API (Task 6). Tests: mapping matrix, dedup counter, auto-close, recent_alerts shape.

### Task 5: LLM narration (OpenCode provider)

`backend/app/llm/provider.py` (interface + `TemplateNarrator` fallback), `backend/app/llm/opencode.py` (httpx AsyncClient, chat completions, JSON schema in prompt, 10s timeout, one retry), `backend/app/llm/narrate.py` (narrate_alert(alert, finding, point, equipment) → explanation+recommended_action; called async post-creation — scheduler fire-and-forget task; alert usable before narration lands). Settings: `opencode_api_key: str = ""` etc; no key → TemplateNarrator. Templates: per parameter family, Hebrew, include measured value/threshold/ETA when trend. Tests: template output for each family; opencode client against a `respx`-mocked endpoint (success, malformed JSON → retry → fallback, timeout → fallback); never blocks alert creation.

### Task 6: Notification engine + alerts API

`backend/app/notify/engine.py`: on alert open/dedup-refresh/escalation — resolve recipients by matrix×scope (national mgr + regional of branch + on-call contractor placeholder role=technician for critical; regional for warning; subscription-based info), apply mute + quiet hours, write `NotificationDelivery` rows + `OutboxMessage` (sms/email rendered Hebrew) + enqueue WS/push payloads. `MuteRule` model. Escalation scheduler job (critical, open, unack >2h → redeliver + national). `backend/app/api/alerts.py`: `GET /api/alerts?filter=all|open|critical|warning|info` (scoped, PRD §5.1 order: newest first), `POST /api/alerts/{id}/ack`, `POST /api/equipment/{id}/mute {days≤7, reason}` (+unmute), `GET /api/alerts/badge` → open count for tab, `GET /api/outbox` (national only). Migrations for MuteRule/NotificationDelivery/OutboxMessage. Tests: matrix routing per severity×role, quiet-hours suppression (critical passes), mute behavior, escalation job, ack, badge, outbox rendering.

### Task 7: Delivery transports — notifications WS + Web Push

`backend/app/api/notify_ws.py`: `WS /api/ws/notifications` per Global Constraints (re-auth every 60s in-loop; broadcast registry in-process: `notify/bus.py` simple asyncio pub-sub; engine publishes, sockets subscribe filtered by user scope). Web Push: `pywebpush` + VAPID (settings `vapid_private_key/public_key/claims_email`; script `python -m app.notify.gen_vapid` prints a pair for .env); `POST /api/push/subscribe` stores subscription JSON on user; engine sends push for critical (immediate) / warning (hourly batch — scheduler); failures prune subscription. deploy/.env.example + compose pass-through. Tests: bus pub-sub, WS receives alert event (TestClient pattern from live_ws), re-auth disconnect on revoked session (revoke mid-stream with fast re-auth interval), push payload build + prune-on-410 (mock pywebpush).

### Task 8: Frontend — alerts center, toasts, badge, sync mandate

Alerts screen per PRD §5: filter chips (הכל | פתוחות | קריטי | אזהרה | מידע), alert cards (severity dot pulsing for critical, branch+system+time context, title, explanation, recommended action box, repeat counter, ack button, "התקבלה כעת" highlight for <60s old), empty state. Toast component (bottom corner, 6s auto-dismiss, severity styling, click → /alerts, critical sound optional off). `useNotificationsSocket` hook (reconnect like live hook) → toasts + badge count (TabNav wired live) + alerts-list live refresh. Web Push: service worker `frontend/public/sw.js` (push event → showNotification, click → focus/open /alerts), subscribe flow on login (permission prompt UX: small banner, not automatic), VAPID public key from `GET /api/push/vapid-key`. Branch page 60s background sync (P4 mandate — keep last-good data). recent_alerts card on overview goes live (links to /alerts). Tests: filter logic, toast lifecycle (fake timers), badge updates on WS event, card rendering incl. Hebrew fields, branch-page interval test (mirror overview's).

### Task 9: Smoke + visual

Full stack: provision; force a crossing fast (UPDATE threshold_config SET warning=1.0 for vibration default as national manager via API — proving tunable-thresholds live per PRD §9.2 — or SQL); within one tick: alert row exists, toast frame on WS, NotificationDelivery rows per matrix, OutboxMessage rendered Hebrew SMS, badge count >0, overview recent_alerts populated, branch score dropped per §9.1; ack → escalation timer cleared; Playwright: alerts screen screenshot (cards + filters), toast visible screenshot on overview, verify Hebrew rendering; restore threshold; teardown. UAT §11.2: measure crossing→WS-toast latency ≤10s from the crossing tick. Fix-and-commit anything broken.

---

## Self-Review
1. **Coverage:** PRD §5 screen+fields ✔ (T8), §5.2 lifecycle (open/closed now, service-call Plan 6 — documented) ✔, §6.1 matrix ✔ (T6), §6.2 rules (toast 6s/dedup/escalation/quiet/mute/log) ✔ (T6/T8), §9.2 tunable+audited thresholds ✔ (T1/T2), trend prediction w/ ETA+confidence (spec §4.2) ✔ (T3), LLM narration (spec §4.5, ADR 0002 boundaries) ✔ (T5), Web Push + outbox (spec §4.4, option-A scope) ✔ (T7/T6), P4 mandates ✔ (T7 re-auth, T8 sync), UAT §11.2 measured ✔ (T9).
2. **Placeholders:** contracts exact; Hebrew strings specified at dispatch time where PRD-verbatim.
3. **Consistency:** severity mapping matches P3 decision; DEDUCTIONS extension keeps §9.1 fixtures intact (info=0); alert dedup keys match PRD §6.2; forecaster detail schema matches spec §4.1 warp-hook expectations.
