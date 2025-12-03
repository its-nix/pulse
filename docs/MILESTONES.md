# PdM PoC — Milestones

Current active milestone: **M1 — Vertical Slice (EWMA Slow Leak)**  
Agents: do not add tasks for later milestones unless explicitly instructed.

---

## Milestone M1 — Vertical Slice (EWMA Slow Leak)

Scope:

- Single plumbing sensor: `LEAK_SENSOR_01`.
- EWMA drift anomaly detection.
- Full pipeline:
  - synthetic-generator → ingestion-service → anomaly-service → alert-service → ai-insight-service → telegram-service → dashboard-api → Web UI.

Definition of Done:

- Synthetic generator emits realistic normal + leak-phase data for `LEAK_SENSOR_01`.
- EWMA drift is detected and produces `anomalies.detected` events.
- Alert service creates HIGH-severity alerts for leak anomalies.
- AI insights are generated and stored.
- `GET /alerts` shows leak alerts in the triage view.
- `GET /alerts/{id}` shows alert detail including trend and insight.
- A HIGH leak alert triggers a Telegram message to a test chat ID.

Status: NOT_STARTED (update this manually as you progress).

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

## Milestone M5 — Dashboard Polish & ThingsBoard Integration

Scope:

- Improve UI layout and usability.
- Add WebSocket push for live triage updates.
- Integrate ThingsBoard for telemetry dashboards and optionally mirror PdM alerts as ThingsBoard alarms.

Status: NOT_STARTED