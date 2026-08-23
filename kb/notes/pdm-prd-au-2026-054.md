---
type: resource
domain: product
tags: [prd, pdm, smart-building]
author: Lior-Nis
created: 2026-08-18
status: evergreen
sources: [prd_v0_1.docx]
---

# PdM PRD AU-2026-054

The product requirements document for the predictive-maintenance smart-building
system, written in Hebrew, stored at the repo root as `prd_v0_1.docx`.

Canonical English terms for its Hebrew vocabulary live in the repo-root
`CONTEXT.md` (Scenario, Prediction, Health Score, Channel Outbox). The Health
Score weights and deduction rules are specified in PRD §9.1 and implemented
per [[deterministic-prediction-engine]]'s companion scoring module — with the
caveat in [[health-band-can-hide-open-critical]].

Related: [[deterministic-prediction-engine]], [[kb-contribution-workflow]]
