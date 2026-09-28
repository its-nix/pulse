---
type: finding
domain: engineering
tags: [prediction, forecast, bearing-fault, synthetic-data, ingest]
author: Lior-Nis
created: 2026-09-28
status: draft
---

# Linear Trend ETA Lands Late On Accelerating Bearing Wear

The [[deterministic-prediction-engine]] fits a straight line (OLS) to the last
7 days of `readings_hourly` and extrapolates to the critical threshold. Bearing
wear in [[pdm-synth-compressor-bearing-dataset]] accelerates (severity ∝
elapsed^1.1–1.6), so the fitted line is shallower than the curve's current
slope and the **ETA comes out later than the true crossing**.

Measured on the ingest contract fixture (`compressor-00050`, seed 50, replayed
14 days through `POST /api/ingest/v1/readings`,
`backend/tests/test_ingest_replay_e2e.py`): ground-truth RUL at day 14 is
**4.7 days**; a quick offline fit over the same window gave an ETA of about
**7 days**. Across 60 synth seeds, instances with a clean trend (R² ≥ 0.6)
showed ETA/RUL of roughly 1.5–2×. Instances early in their ramp mostly fail the
R² ≥ 0.6 guard and get no trend finding at all.

Implications:
- Don't claim ETA accuracy tighter than "within 2×" for bearing wear until
  real data says otherwise; the e2e test uses that tolerance.
- The error goes in the less safe direction: late, not early. Worth
  revisiting (shorter window, or a convex fit) once pilot data exists.

Related: [[iso-velocity-rms-cannot-see-early-bearing-defects]], [[wall-clock-due-replay-self-heals-a-live-feed]]
