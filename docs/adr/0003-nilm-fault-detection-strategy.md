# 0003 — NILM + MCSA disaggregation as the strategy for the ML detection track

Date: 2026-08-19
Status: accepted

## Context

ADR 0002 built v0.1 detection as a deterministic engine (PRD §9.2 thresholds +
regression trend forecasting) and explicitly deferred learned ML models, while
flagging the engine's structured-finding interface as "the seam where an ML scorer
could later slot in beside the rule engine." That ML track is now starting (synthetic
data generator → pretraining → evaluation → benchmarking).

The PRD's real electrical instrumentation is aggregate-only: a single panel-level
current sensor (זרם רגעי — לוח ראשי) with no per-equipment submetering. The one
exception is the compressor, which gets a dedicated vibration sensor (§4.2,
§9.2 — RMS mm/s, ISO 10816-3 thresholds). Any future equipment this system
monitors is unlikely to get its own dedicated sensor by default — new
instrumentation is a real cost per client site.

The question this ADR settles: what fault-detection paradigm should the ML track
target, given that constraint?

Options considered:

- **A. NILM-style disaggregation + MCSA** — infer individual equipment fault state
  from the panel-level aggregate current signal (load disaggregation), fused with
  motor current signature analysis (MCSA — bearing-defect sidebands around line
  frequency in a motor's own current draw) for the specific case of rotating
  machinery faults. Targets instrumentation the client already has or can add
  cheaply (one aggregate sensor), not one sensor per piece of equipment.
- **B. Dedicated per-equipment sensors for every fault type** — extend the
  vibration-sensor pattern to every new equipment/fault combination as it's added.
  Highest per-signal fidelity, but doesn't scale: every new fault type is a new
  hardware line item and installation cost per branch.
- **C. Vibration-only, electrical signals ignored for fault detection** — keep
  today's scope (compressor vibration) and never use the panel current for
  detection, only for the existing energy/phase-imbalance rules. Simplest, but
  abandons the aggregate signal's detection potential entirely and blocks
  detection for any equipment that will never get a dedicated sensor.

## Decision

Build option A. NILM-style signal disaggregation, fused with MCSA for rotating
machinery, is the primary strategy for the ML-based detection track: infer
individual equipment fault state from the panel-level aggregate current signal
rather than requiring new dedicated per-equipment sensors.

The compressor is the first target, because it is the one piece of equipment with
*both* a dedicated fault-relevant sensor (vibration, giving a ground-truth signal
to validate against) and a well-understood electrical fault signature (bearing-wear
MCSA current sidebands are established theory). This makes it possible to validate
the disaggregation approach against an independent existing signal before trusting
it as the sole detector for equipment that will never get one.

This directly shapes the synthetic data generator's design (in progress as of this
ADR): it must be physics-first, not curve-fit-to-a-demo-timeline. Individual
equipment loads (starting with the compressor motor, including its MCSA-style
bearing-fault current sidebands) are simulated with full ground truth, then
*composed* by summation into a synthetic panel-level aggregate — mirroring how the
real aggregate signal physically arises — rather than simulating the aggregate
directly as its own independent curve (the existing demo `app/simulator/`
approach, which is correct for its purpose — presentable live demos — but not
physically compositional). This produces (aggregate, per-load ground truth) pairs,
the training/eval shape NILM disaggregation requires.

## Consequences

- The generator's success criterion is not just "is the composed aggregate
  plausible" but an explicit **signal-separability check**: is the target
  equipment's fault signature actually recoverable from the aggregate it's summed
  into? A generator that produces a physically-labeled but practically
  inseparable signal doesn't serve this strategy.
- Extending past the compressor requires a physical/electrical load model per
  new equipment type before its faults become disaggregation targets (e.g. panel
  harmonics from nonlinear loads, UPS charger draw) — scoped incrementally,
  compressor first, not built speculatively for all four PRD systems at once.
- This does not change the v0.1 client-facing scope: the compressor's dedicated
  vibration sensor and the deterministic engine (ADR 0002) remain the shipped
  detection path. NILM/MCSA is the ML scorer that would eventually feed the same
  structured-finding interface alongside it, initially as a corroborating signal,
  not a replacement.
- Real deployment eventually needs validation against genuine aggregate current
  data (sim2real gap) — not resolved by this ADR, flagged as a future risk for
  the evaluation/benchmarking tasks downstream of the generator.
- `app/simulator/` (live demo) is unaffected by this ADR — see the synthetic data
  generator design spec for why it stays a separate, DB-coupled system rather than
  being replaced now.
