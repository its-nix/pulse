---
type: decision
domain: engineering
tags: [prediction, llm, architecture]
author: Lior-Nis
created: 2026-08-18
status: evergreen
sources: [docs/adr/0002-deterministic-prediction-engine.md]
---

# Deterministic Prediction Engine

Predictions (ETA to threshold crossing + confidence) are computed by a
deterministic engine — a rolling regression over a parameter's recent trend,
extrapolated to its critical threshold. **The LLM never computes predictions;
it only narrates them in Hebrew.**

Decided in ADR 0002 (`docs/adr/0002-deterministic-prediction-engine.md`).
Any future ML work (see the pretraining/benchmark backlog) must preserve this
boundary: models may replace the regression *inside* the engine, but the
narrate-only role of the LLM stands. That future ML work's actual strategy is
now decided: [[nilm-mcsa-fault-detection-strategy]], built on the
[[physics-composed-synthetic-aggregate-pattern]].

Related: [[pdm-prd-au-2026-054]] [[alerting-rules-engine-off-the-shelf-vs-custom]] [[pulse-tech-stack-recommendations-vs-open-source-alternatives]], [[iso-velocity-rms-cannot-see-early-bearing-defects]], [[linear-trend-eta-lands-late-on-accelerating-bearing-wear]], [[json-nan-passes-pydantic-float-validation]]
