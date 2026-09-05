---
type: decision
domain: engineering
tags: [nilm, mcsa, pdm, detection-strategy, adr]
task: "6hJ5jJRr77ffG7jx"
author: Lior-Nis
created: 2026-08-20
status: evergreen
sources: [docs/adr/0003-nilm-fault-detection-strategy.md]
---

# NILM + MCSA Fault Detection Strategy

The ML-based detection track (the one [[deterministic-prediction-engine]]
explicitly deferred and flagged as a future seam) targets **NILM-style load
disaggregation fused with motor current signature analysis (MCSA)**: infer
individual equipment fault state from the panel-level aggregate current signal
rather than requiring a new dedicated sensor per equipment/fault type.

Why this matters beyond the obvious "no new hardware" pitch: the real product
([[pdm-prd-au-2026-054]]) only ever gets one aggregate electrical signal per
branch (the main-panel current) plus a small number of dedicated sensors
(currently just compressor vibration). Any new fault type the team wants to
detect competes for a new hardware line item per client site unless it can be
recovered from the aggregate. NILM/MCSA is the strategy that avoids that
constraint scaling linearly with fault types.

Full decision record: `docs/adr/0003-nilm-fault-detection-strategy.md`. Full
canonical definition: `CONTEXT.md`'s "NILM Fault Detection" term.

Key scoping choice worth remembering: the compressor is the first and only v1
target specifically *because* it already has an independent dedicated sensor
(vibration) to validate the electrical/disaggregation approach against, before
trusting it standalone for equipment that will never get one. Don't skip this
validation step when extending to a new equipment type that lacks a second
signal to check against.

Related: [[physics-composed-synthetic-aggregate-pattern]], [[deterministic-prediction-engine]], [[compressor-bearing-benchmark-dataset-selection]], [[iso-velocity-rms-cannot-see-early-bearing-defects]], [[no-public-dataset-pairs-panel-aggregate-current-with-fault-labels]]
