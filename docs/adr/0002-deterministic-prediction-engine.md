# 0002 — Deterministic prediction engine (thresholds + trend forecasting), LLM narrates only

Date: 2026-07-09
Status: accepted

## Context

The PRD (AU-2026-054) promises failure prediction ("חיזוי כשל", probability and
time-horizon to failure) but does not specify how predictions are computed. Options
considered for v0.1:

- **A. Deterministic engine** — PRD §9.2 threshold rules + rolling-regression trend
  forecasting extrapolated to threshold intersection (ETA to failure), with fit
  quality as the confidence figure.
- **B. Learned ML models** (anomaly detection, RUL estimation) — requires training
  data we would have to synthesize anyway, is non-deterministic in demos, and is not
  auditable by clients.
- **C. Scripted predictions** hardcoded in demo Scenarios — breaks the moment a
  client tweaks a threshold (which PRD §9.2 explicitly allows) and expects the
  system to react.

## Decision

Build option A. Two cooperating deterministic mechanisms:

1. **Rule engine** — implements the PRD §9.2 threshold table verbatim (warning /
   critical per parameter, tunable per-equipment by the national manager, changes
   audit-logged). Threshold crossings raise Alerts and drive the Health Score
   deductions from PRD §9.1.
2. **Trend forecaster** — per degradation-type parameter, fits a rolling regression
   over the recent window; when the trend is significant, extrapolates to the
   critical threshold. The intersection date is the predicted time-horizon to
   failure; goodness-of-fit maps to the displayed confidence.

The **LLM (external, via OpenCode API) narrates only**: it converts the engine's
structured findings into the Hebrew natural-language explanation and recommended
action shown on Alert cards and AI-Insight cards. The LLM never decides whether
something is failing.

## Consequences

- Demos are reproducible and thresholds are live-tunable — changing a threshold
  recomputes health scores and shifts alert timelines in front of the client.
- No hallucinated alerts: every Alert traces to an auditable rule or trend fit.
- Real ML (learned models) is deferred; the engine's structured-finding interface is
  the seam where an ML scorer could later slot in beside the rule engine.
- The simulator must generate degradation curves realistic enough for regression
  fitting to produce sensible ETAs — simulator and forecaster are co-designed.
- If the LLM API is down, the system degrades gracefully: alerts still fire with
  templated text; only the polished narration is lost.
