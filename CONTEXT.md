# CONTEXT

Glossary of canonical terms for the predictive-maintenance (PdM) smart-building
system. Terms map 1:1 to the Hebrew terms used in the PRD (AU-2026-054) where noted.

## Terms

- **Scenario** — a scripted, triggerable storyline of synthetic equipment degradation
  (e.g., "compressor bearing wear over 14 simulated days") used to drive live demos.
  Triggering a Scenario causes the simulated measurements of one piece of Equipment
  to evolve realistically until thresholds are crossed and Alerts fire. A Scenario is
  demo machinery, not a domain object visible to end clients.

- **Prediction** — a deterministic statement that a monitored parameter will cross
  its critical threshold at an estimated future time. Produced by fitting a rolling
  regression to the parameter's recent trend and extrapolating to the threshold;
  carries an ETA (time-horizon to failure) and a confidence derived from fit
  quality. Predictions are computed by the engine, never by the LLM; the LLM only
  narrates them in Hebrew (per ADR 0002).

- **Health Score** — the 0–100 score per branch and per building system, computed
  exactly per PRD §9.1: weighted system average (HVAC 35%, electrical panel 25%,
  UPS & emergency 25%, environment 15%), starting at 100 with deductions per active
  violation (critical −30, warning −12, significant deterioration trend −8),
  restored when the violation closes.

- **Channel Outbox** — the inspectable log where notification deliveries on
  not-yet-integrated transports (SMS, email) land in v0.1. The notification engine
  runs the full channel matrix from the PRD (severity routing, dedup, quiet hours,
  escalation) for real; only the last-mile transport is stubbed. In-app and Web Push
  deliveries are real; an Outbox entry shows exactly what an SMS/email *would* have
  contained and to whom. Replaced per-transport by real providers in Phase B.

- **NILM Fault Detection** — the ML-based detection strategy (ADR 0003) of
  inferring individual equipment fault state from the panel-level aggregate current
  signal (זרם רגעי — לוח ראשי) via load disaggregation (NILM) fused with motor
  current signature analysis (MCSA) for rotating machinery, rather than requiring a
  new dedicated sensor per equipment/fault type. Not a client-visible product
  capability in v0.1 — it is the target for the synthetic-data → pretraining →
  evaluation track, feeding the same structured-finding interface as the
  deterministic engine (ADR 0002) once validated, starting with the compressor
  (validated against its existing dedicated vibration sensor before being trusted
  for equipment that never gets one).
