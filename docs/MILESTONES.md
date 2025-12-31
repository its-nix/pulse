  # PdM PoC — Milestones

Current active milestone: **M1 — Vertical Slice (EWMA Slow Leak)**  
Agents: do not add tasks for later milestones unless explicitly instructed.

---

## Milestone M1 — Vertical Slice (EWMA Slow Leak)

Scope:

- Multi-sensor demo anchored on plumbing (`LEAK_SENSOR_01`) plus additional HVAC/electrical signals from the synthetic generator to avoid a later scale-up cliff.
- EWMA drift anomaly detection.
- Full pipeline:
  - synthetic-generator → ingestion-service → anomaly-service → alert-service → ai-insight-service → telegram-service → thingsboard-bridge → ThingsBoard.

Definition of Done:

- Synthetic generator emits realistic normal + leak-phase data for `LEAK_SENSOR_01`.
- EWMA drift is detected and produces `anomalies.detected` events.
- Alert service creates HIGH-severity alerts for leak anomalies.
- AI insights are generated and stored.
- `thingsboard-bridge` forwards telemetry/alerts/insights to ThingsBoard.
- ThingsBoard alarm triage dashboard shows leak/multi-sensor alarms with severity, status, and filtering.
- ThingsBoard alert detail dashboard shows alarm info, AI insights (as device attributes), sensor trend chart, and metadata.
- A HIGH leak alarm triggers a Telegram message to a test chat ID.
- Demo mode can be triggered from ThingsBoard or external script.

Status: IN_PROGRESS (core services and bridge complete; alert-status sync + dashboard polish pending).

---

## Milestone M2 — HVAC Multivariate Anomaly (Isolation Forest)

Scope:

- Add HVAC sensors (e.g. motor current + airflow).
- Implement Isolation Forest-based multivariate anomaly detection.
- Generate alerts and insights for HVAC failure scenarios.

Status: NOT_STARTED

---

## Milestone M3 — Electrical THD Drift

Scope:

- Add electrical sensors measuring THD.
- Implement EWMA drift detection for THD.
- Alerts + insights for power quality issues.

Status: NOT_STARTED

---

## Milestone M4 — Stuck Sensor Detection

Scope:

- Detect zero-variance / stuck sensors across multiple systems.
- Proper severity and recommendations.

Status: NOT_STARTED

---

## Milestone M5 — Dashboard Polish (Post-M1)

Scope:

- Optional dashboard/widget polish once M1 multi-sensor slice is demo-ready.
- Advanced ThingsBoard rule chains or widgets as requested by stakeholders.

Status: NOT_STARTED (reserved for future refinement after M1 sign-off)
