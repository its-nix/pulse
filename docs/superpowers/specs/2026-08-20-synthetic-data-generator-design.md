# Synthetic data generator — physics-first, NILM-aligned design

**Status:** design approved in brainstorming (2026-08-19/20). Implementation plan not
yet written — see "Next" at the end.

**Why:** the team's ML detection track (Todoist: "Build a synthetic data generator" →
pretraining → evaluation → benchmarking) needs bulk, labeled training data. ADR 0003
sets the strategy this generator must serve: NILM-style disaggregation fused with
motor current signature analysis (MCSA), inferring equipment fault state from the
panel-level aggregate current signal rather than requiring a new dedicated sensor per
equipment/fault type. See ADR 0003 and CONTEXT.md's "NILM Fault Detection" term for
the product-level decision this spec implements.

## 1. Relationship to the existing simulator

`backend/app/simulator/` + `backend/app/demo/` already provide a deterministic
healthy-signal model (`catalog.py`, `signal.py`) and 7 hand-tuned degradation
"Storylines" (`storylines.py`, composed via `overlay.py`), driving live demo Scenarios
and doubling as engine regression-test fixtures. That system is correct for its
purpose — presentable, DB-coupled, real-time-paced live demos — and is **not touched
by this work**. Its curves are tuned for human-presentable crossing times, not
physical fidelity, and it simulates each parameter's aggregate value directly rather
than composing it from physical sources.

This generator is a separate, new top-level package (not nested in `backend/app/`)
because bulk/offline ML data generation is a different runtime concern than the live
web service — it should not import `backend.app.*` or share its deployment, and it
needs dependencies (scipy, pandas/pyarrow) the lean FastAPI backend doesn't carry.
It mirrors the handful of PRD-sourced constants it needs (e.g. the §9.2 vibration
thresholds) as its own source of truth, with a comment pointing at the PRD section so
drift is visible rather than silent.

## 2. Scope for v1: the compressor only, done physically

One piece of equipment — the HVAC compressor motor and its bearing-wear fault — done
with real electromechanical grounding, not four systems each still curve-fit. This is
the flagship scenario, has the richest literature (ISO 10816-3 for vibration, MCSA
sideband theory for current), and is the one equipment with an *independent* existing
signal (dedicated vibration sensor) to validate the electrical/NILM approach against.
Panel, UPS, and environment extend the same pattern later, each needing its own
physical/electrical load model (panel: nonlinear-load harmonics; UPS: electrochemical
aging) before their faults become disaggregation targets — not built speculatively now.

## 3. Architecture

```
synth/
  catalog.py          # mirrored PRD constants (thresholds, nominal ranges) — comments cite PRD §
  motor.py             # induction motor + bearing-defect physical model (current, vibration)
  degradation.py        # stochastic severity-state trajectory sampling
  compose.py            # NILM aggregate composition (sum equipment loads -> panel current)
  labels.py             # derive fault-type / severity / RUL / threshold-state from one severity trajectory
  export.py             # bulk vectorized generation -> Parquet with feature + label columns
  separability.py        # signal-separability validation harness (baseline disaggregation check)
```

> **As built (see the plan, which is the binding authority where it and this
> spec differ).** The single `motor.py` sketched above and its unified
> `value_at(instance, channel, t)` interface (§3.2, §6) were split during
> planning into two modules with two differently-shaped functions, plus a
> third for the shared kinematics. There is no `motor.py` — look for:
>
> | Spec says | Actually shipped |
> | --- | --- |
> | `motor.py` — current | `current.py` — `current_waveform_at(instance, t_days, *, duration_s, sample_rate_hz) -> np.ndarray` (a waveform snippet, amps) |
> | `motor.py` — vibration | `vibration.py` — `vibration_rms_at(instance, t_days) -> float` (a scalar broadband RMS, mm/s) |
> | (not called out) | `bearing.py` — `bpfo_hz(instance)`, the defect kinematics both the current model and the separability harness consume |
>
> The two channels are shaped differently because they are consumed
> differently: MCSA needs a *spectrum* to find sidebands in, while the
> threshold labels and the exported feature column need the same scalar
> overall-RMS the live product already computes. Forcing both behind one
> `value_at` returning a float would have made the current channel useless for
> its only purpose.
>
> This does not lose the extension seam §3.2 and §6 were protecting, it just
> makes it two functions instead of one. Both remain pure functions of
> `(instance, t_days)` reading the *same* `degradation.severity_at` value, so
> a higher-fidelity ODE-based model or a streaming driver still slots in by
> replacing these functions without touching degradation, composition,
> labeling, or export. `tests/test_consistency.py` is the cross-channel guard
> that the two stay views of one severity state.

### 3.1 Degradation trajectory (`degradation.py`)

One canonical **severity state** per simulated instance: a scalar 0→1 trajectory
over time, sampled stochastically per instance rather than following one fixed
demo-tuned curve:

- Randomized onset time, growth rate, and an accelerating-growth exponent (severity
  growth speeds up as severity increases — consistent with real bearing spall-growth
  behavior, not linear).
- Randomized per-instance motor/bearing parameters (rated power, pole count, shaft
  speed, bearing geometry — ball count, pitch diameter, contact angle — which set the
  defect frequencies BPFO/BPFI) and sensor-noise characteristics, for Monte Carlo
  diversity across generated instances.
- Pure function of `(instance_params, t) -> severity`, no hidden state — same
  determinism discipline the existing simulator's `signal.py` already follows.

### 3.2 Signal synthesis (`motor.py`)

Parametric/analytic, not a numerical ODE simulation (see §6 for why, and the
extension seam for later):

- **Current**: 50Hz (Israel line frequency) fundamental at an amplitude derived from
  the instance's nameplate power/voltage/power-factor, plus amplitude-modulated
  sidebands at `f_line ± n·f_defect`, sideband amplitude scaled by the instance's
  severity state at that timestamp (MCSA theory).
- **Vibration**: running-speed harmonic (present in any real motor) + BPFO/BPFI
  defect-frequency harmonics, amplitude scaled by the same severity state.
- Both signals read the *same* severity-state value for a given `(instance, t)` —
  current and vibration are guaranteed physically consistent with each other, since
  they share one underlying defect rather than being independently curve-fit.
- Interface: `value_at(instance, channel, t) -> float` (channel = `current` |
  `vibration`), pure and time-indexed — this is the seam a future higher-fidelity
  ODE-based motor model (§6) or a streaming driver (§7) can sit behind without
  touching degradation, composition, labeling, or export.

### 3.3 NILM aggregate composition (`compose.py`)

The panel-level aggregate current is **not** simulated directly — it is the sum of
the compressor's current (§3.2) plus a background-load model for the rest of the
panel (other HVAC units, lighting, UPS charger — simplified stochastic/daily-cycle
loads at v1, not individually physically modeled yet). This mirrors how the real
signal physically arises and produces the `(aggregate, per-load ground truth)` pair
shape a NILM disaggregation model needs — the reason this composition step exists at
all, per ADR 0003.

### 3.4 Labels (`labels.py`)

Since the generator knows each instance's full severity trajectory in advance, all
requested label types are derived views of the one canonical severity state, not
separate choices:

- **Fault-type / healthy** — `bearing_wear` once severity > 0, else `healthy`.
- **RUL** — simulated time from `t` until the trajectory's known future
  threshold-crossing.
- **Threshold state** — `healthy` / `warning` / `critical`, computed by applying the
  PRD's own vibration thresholds (4.5 / 7.1 mm/s, §9.2) to the derived vibration RMS
  at `t`, so labels are directly comparable to what the live deterministic engine
  (ADR 0002) would compute on the same signal.

### 3.5 Separability validation (`separability.py`)

The generator's success criterion per ADR 0003 is not just "is the composed aggregate
physically plausible" — it's "is the compressor's fault signature actually
recoverable from the aggregate it's summed into." This module runs a baseline
disaggregation/spectral-subtraction method against generated `(aggregate,
per-load-ground-truth)` pairs and reports a separability metric, so a generator that
produces labeled-but-practically-inseparable data is caught rather than silently
shipped. This is also the software-side counterpart to Arieln3's physical arduino
experiment (Todoist) — the eventual sim2real step re-runs this same method against
real arduino-collected aggregate current data.

### 3.6 Bulk export (`export.py`)

Vectorized (numpy) generation across many randomized instances × time windows,
written to Parquet: feature columns (raw or windowed/featurized signal) + label
columns (§3.4). This is the v1 output mode and the one "Do pretraining on the
synthetic data" consumes.

## 4. Streaming mode — designed for, not built

Per team decision: the core (§3.1–3.4) is pure and time-indexed specifically so a
future streaming adapter — a driver loop calling `value_at`/`compose` once per tick
instead of over a bulk array — could later replace `app/simulator`'s curve-based
approach with this physically-composed one. Actually wiring that into
`tick.py`/`overlay.py` is explicitly **out of scope for this round** — a separate
future task, not blocked by anything here.

## 5. Testing

- Unit tests per module against known closed-form values (e.g. sideband frequency
  location for a given bearing geometry + shaft speed matches the textbook formula).
- Property tests: severity monotonically non-decreasing pre-threshold-plateau;
  current/vibration severity-consistency (same severity state, both channels move
  together).
- `separability.py`'s metric itself gets a regression test against a known
  synthetic case with an intentionally inseparable configuration (should score low)
  and an intentionally clean one (should score high) — a sanity check on the
  validator, not just the generator.

## 6. Why parametric, not a numerical ODE motor simulation

Considered and rejected for v1: integrating the induction motor's full
electromagnetic + mechanical dynamics (dq-frame model) with the defect as a
torque/airgap perturbation, from which current and vibration would emerge as
simulation outputs rather than separately-formulated equations. Highest physical
fidelity, but a substantial modeling effort, computationally expensive at the sample
rates needed across many long bulk-generated trajectories, and harder to validate.
The parametric approach (§3.2) is grounded in the same established fault-signature
theory (MCSA sidebands, BPFO/BPFI) without that cost, and the `value_at` interface
is kept as a clean seam so an ODE-based model could replace it later without
touching anything downstream.

## 7. Out of scope for this round

- Panel, UPS, environment physical models (compressor only, see §2).
- Streaming-mode wiring into `app/simulator`/`app/demo` (§4).
- Building/training an actual NILM disaggregation *inference* model — this spec
  covers generating data shaped for one, not building one.
- Real hardware validation (Arieln3's physical arduino experiment track, linked but
  separately owned).

## Next

Per the brainstorming/writing-plans workflow: this spec needs the user's review
before an implementation plan is written. Ask before invoking writing-plans.
