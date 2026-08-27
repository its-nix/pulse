# Synthetic Data Generator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a physics-first synthetic data generator for the compressor bearing-wear fault: individual-load electromechanical signals (current + vibration, MCSA bearing-defect sidebands) composed into a synthetic NILM panel-level aggregate, with derived labels and a signal-separability validation harness, exported in bulk for ML pretraining.

**Architecture:** A new, independent top-level Python package (`synth/`), not importing `backend/app/*`. Pure, deterministic functions of `(instance, t_days)` throughout — no hidden RNG state, no wall-clock reads — mirroring the determinism discipline `backend/app/simulator/signal.py` already establishes in this codebase. Randomization only happens once, at instance-sampling time (`instance.sample_instance`); every signal/label function evaluated afterward is pure.

**Tech Stack:** Python 3.12, numpy (signal synthesis + FFT), pandas + pyarrow (bulk export to Parquet), pytest, ruff. Managed with `uv` (matches `backend/`'s existing convention).

**Spec:** `docs/superpowers/specs/2026-08-20-synthetic-data-generator-design.md`

## Execution setup (before Task 1)

Run this plan inside an isolated git worktree/branch created via
`superpowers:using-git-worktrees` — **do not** use the current `kb-bootstrap`
branch. That branch's working tree already carries unrelated uncommitted WIP
(auth-endpoint rate limiting, tracked separately as its own Todoist task) and
`kb-bootstrap`'s own scope is unrelated to this generator. Branch off `main`.

## Global Constraints

- Python >=3.12; package name `synth`, importable module `synth` (source at `synth/synth/`, tests at `synth/tests/`), independent `pyproject.toml` — no import of `backend.app.*` at runtime or test time (design spec §1).
- v1 scope is the compressor only, outer-race bearing defect (BPFO) only (design spec §2, §6) — do not add panel/UPS/environment or other defect types (BPFI/BSF/FTF) in this plan.
- Line frequency: 50.0 Hz (Israel grid).
- PRD §9.2 vibration thresholds (mirrored, not imported, from `CONTEXT.md`/PRD — see `synth/synth/catalog.py`): warning 4.5 mm/s, critical 7.1 mm/s.
- Every signal/label function takes `(instance, t_days, ...)` and returns the same output for the same input every time — no stateful RNG, no `datetime.now()`. Any "noise" is derived deterministically from a hash of its arguments (see `synth/synth/noise.py`, Task 3).
- Streaming mode is *not* built in this plan (design spec §4) — every function is time-indexed/pure specifically so that's possible later, but no driver loop or `backend/app/simulator` integration happens here.
- Building an actual NILM disaggregation *inference* model is out of scope (design spec §7) — `separability.py` (Task 9) is a validation *metric*, not a trained model.

---

### Task 1: Package scaffold

**Files:**
- Create: `synth/pyproject.toml`
- Create: `synth/synth/__init__.py`
- Test: `synth/tests/test_smoke.py`

**Interfaces:**
- Consumes: nothing (first task)
- Produces: an installable `synth` package that later tasks add modules to

- [ ] **Step 1: Write the failing test**

```python
# synth/tests/test_smoke.py
import synth


def test_package_importable():
    assert synth is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd synth && python -m pytest tests/test_smoke.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'synth'` (the package/pyproject don't exist yet)

- [ ] **Step 3: Create the package**

```toml
# synth/pyproject.toml
[project]
name = "pdm-synth"
version = "0.1.0"
description = "Physics-first synthetic data generator for the PdM NILM/MCSA fault-detection ML track"
requires-python = ">=3.12"
dependencies = [
    "numpy>=2.5.1",
    "pandas>=2.2",
    "pyarrow>=17.0",
]

[dependency-groups]
dev = [
    "pytest>=8.2",
    "ruff>=0.5",
]

[tool.pytest.ini_options]
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "W", "I", "UP", "B"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["synth"]
```

```python
# synth/synth/__init__.py
"""Physics-first synthetic data generator for the compressor bearing-wear
fault (design spec: docs/superpowers/specs/2026-08-20-synthetic-data-generator-design.md).
Independent of backend/app/* — see that spec's §1 for why.
"""
```

Run: `cd synth && uv sync`
Expected: creates `synth/.venv` and `synth/uv.lock`, installs the package in editable mode plus pytest/ruff.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd synth && uv run pytest tests/test_smoke.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synth/pyproject.toml synth/synth/__init__.py synth/tests/test_smoke.py synth/uv.lock
git commit -m "feat(synth): scaffold the synthetic data generator package"
```

---

### Task 2: Instance parameter model + sampling

**Files:**
- Create: `synth/synth/instance.py`
- Test: `synth/tests/test_instance.py`

**Interfaces:**
- Consumes: nothing
- Produces: `MotorParams`, `BearingParams`, `DegradationParams`, `CompressorInstance` (frozen dataclasses); `sample_instance(instance_id: str, seed: int) -> CompressorInstance`. `CompressorInstance` fields: `instance_id: str`, `motor: MotorParams`, `bearing: BearingParams`, `degradation: DegradationParams`, `vibration_baseline_mm_s: float`, `sideband_modulation_depth: float`. `MotorParams`: `rated_power_w`, `line_voltage_v`, `power_factor`. `BearingParams`: `shaft_speed_rpm`, `n_balls`, `ball_diameter_mm`, `pitch_diameter_mm`, `contact_angle_deg`. `DegradationParams`: `onset_day`, `duration_days`, `accel_exponent`.

- [ ] **Step 1: Write the failing test**

```python
# synth/tests/test_instance.py
from synth.instance import sample_instance


def test_sample_instance_is_deterministic_given_same_seed():
    a = sample_instance("i1", seed=42)
    b = sample_instance("i1", seed=42)
    assert a == b


def test_sample_instance_differs_across_seeds():
    a = sample_instance("i1", seed=1)
    b = sample_instance("i1", seed=2)
    assert a != b


def test_sampled_params_are_physically_reasonable():
    instance = sample_instance("i1", seed=7)
    assert 5_000.0 <= instance.motor.rated_power_w <= 15_000.0
    assert 0.75 <= instance.motor.power_factor <= 0.95
    assert 1_400.0 <= instance.bearing.shaft_speed_rpm <= 1_490.0
    assert instance.bearing.n_balls >= 6
    assert instance.degradation.accel_exponent > 1.0
    assert instance.degradation.duration_days > 0.0
    assert instance.vibration_baseline_mm_s > 0.0
    assert 0.0 < instance.sideband_modulation_depth < 1.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd synth && uv run pytest tests/test_instance.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'synth.instance'`

- [ ] **Step 3: Write the implementation**

```python
# synth/synth/instance.py
"""Randomized per-instance compressor parameters. Sampling uses numpy's
Generator (seeded explicitly, no global RNG state) so instance generation is
reproducible. Evaluating an already-sampled instance's signals at a given
time is a separate, pure step done by other modules (degradation.py,
vibration.py, current.py) — this module only produces the frozen parameter
set those functions read.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class MotorParams:
    rated_power_w: float
    line_voltage_v: float
    power_factor: float


@dataclass(frozen=True)
class BearingParams:
    shaft_speed_rpm: float
    n_balls: int
    ball_diameter_mm: float
    pitch_diameter_mm: float
    contact_angle_deg: float


@dataclass(frozen=True)
class DegradationParams:
    onset_day: float
    duration_days: float
    accel_exponent: float


@dataclass(frozen=True)
class CompressorInstance:
    instance_id: str
    motor: MotorParams
    bearing: BearingParams
    degradation: DegradationParams
    vibration_baseline_mm_s: float
    sideband_modulation_depth: float


def sample_instance(instance_id: str, seed: int) -> CompressorInstance:
    """Draw one randomized compressor instance. Pure function of (instance_id, seed)."""
    rng = np.random.default_rng(seed)
    motor = MotorParams(
        rated_power_w=float(rng.uniform(5_000.0, 15_000.0)),
        line_voltage_v=400.0,
        power_factor=float(rng.uniform(0.80, 0.90)),
    )
    bearing = BearingParams(
        # 4-pole 50Hz induction motor (sync speed 1500rpm) with small slip
        shaft_speed_rpm=float(rng.uniform(1_440.0, 1_480.0)),
        n_balls=int(rng.integers(6, 10)),
        ball_diameter_mm=float(rng.uniform(7.0, 12.0)),
        pitch_diameter_mm=float(rng.uniform(35.0, 55.0)),
        contact_angle_deg=0.0,  # deep-groove ball bearing, radial load only
    )
    degradation = DegradationParams(
        onset_day=float(rng.uniform(0.0, 20.0)),
        duration_days=float(rng.uniform(7.0, 30.0)),
        accel_exponent=float(rng.uniform(1.1, 1.6)),
    )
    return CompressorInstance(
        instance_id=instance_id,
        motor=motor,
        bearing=bearing,
        degradation=degradation,
        vibration_baseline_mm_s=float(rng.normal(2.2, 0.3)),
        sideband_modulation_depth=float(rng.uniform(0.01, 0.03)),
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd synth && uv run pytest tests/test_instance.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synth/synth/instance.py synth/tests/test_instance.py
git commit -m "feat(synth): compressor instance parameter model + sampling"
```

---

### Task 3: Deterministic noise helper

**Files:**
- Create: `synth/synth/noise.py`
- Test: `synth/tests/test_noise.py`

**Interfaces:**
- Consumes: nothing
- Produces: `deterministic_seed(instance_id: str, t_days: float, salt: str) -> int`, `deterministic_unit_noise(instance_id: str, t_days: float, salt: str) -> float` (result in `[-3, 3]`), `deterministic_noise_vector(instance_id: str, t_days: float, salt: str, n: int, std: float) -> np.ndarray` (length `n`, mean 0, std `std`)

- [ ] **Step 1: Write the failing test**

```python
# synth/tests/test_noise.py
import numpy as np

from synth.noise import (
    deterministic_noise_vector,
    deterministic_seed,
    deterministic_unit_noise,
)


def test_deterministic_seed_is_stable():
    assert deterministic_seed("a", 1.0, "x") == deterministic_seed("a", 1.0, "x")


def test_deterministic_seed_varies_with_each_argument():
    base = deterministic_seed("a", 1.0, "x")
    assert deterministic_seed("b", 1.0, "x") != base
    assert deterministic_seed("a", 2.0, "x") != base
    assert deterministic_seed("a", 1.0, "y") != base


def test_deterministic_unit_noise_is_bounded_and_stable():
    value = deterministic_unit_noise("a", 1.0, "x")
    assert -3.0 <= value <= 3.0
    assert value == deterministic_unit_noise("a", 1.0, "x")


def test_deterministic_noise_vector_shape_and_determinism():
    a = deterministic_noise_vector("a", 1.0, "x", n=100, std=2.0)
    b = deterministic_noise_vector("a", 1.0, "x", n=100, std=2.0)
    assert a.shape == (100,)
    np.testing.assert_array_equal(a, b)


def test_deterministic_noise_vector_scales_with_std():
    small = deterministic_noise_vector("a", 1.0, "x", n=5000, std=0.1)
    large = deterministic_noise_vector("a", 1.0, "x", n=5000, std=10.0)
    assert large.std() > small.std()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd synth && uv run pytest tests/test_noise.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'synth.noise'`

- [ ] **Step 3: Write the implementation**

```python
# synth/synth/noise.py
"""Deterministic pseudo-randomness for signal synthesis. Every synthesis
function in this package must be a pure function of its (instance, t_days)
arguments — no hidden state — mirroring backend/app/simulator/signal.py's
discipline in the main product codebase. This module derives a reproducible
seed/value from a hash of those arguments, so "noise" is deterministic per
(instance_id, t_days, salt) without a stateful RNG living across calls.
"""
from __future__ import annotations

import hashlib

import numpy as np


def deterministic_seed(instance_id: str, t_days: float, salt: str) -> int:
    key = f"{instance_id}:{t_days}:{salt}".encode()
    digest = hashlib.blake2b(key, digest_size=8).digest()
    return int.from_bytes(digest, "big")


def deterministic_unit_noise(instance_id: str, t_days: float, salt: str) -> float:
    """~N(0,1)-ish scalar clipped to [-3, 3], deterministic in its arguments."""
    rng = np.random.default_rng(deterministic_seed(instance_id, t_days, salt))
    return float(np.clip(rng.normal(0.0, 1.0), -3.0, 3.0))


def deterministic_noise_vector(
    instance_id: str, t_days: float, salt: str, n: int, std: float
) -> np.ndarray:
    """A length-`n` deterministic Gaussian noise vector with standard deviation `std`."""
    rng = np.random.default_rng(deterministic_seed(instance_id, t_days, salt))
    return rng.normal(0.0, std, size=n)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd synth && uv run pytest tests/test_noise.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synth/synth/noise.py synth/tests/test_noise.py
git commit -m "feat(synth): deterministic noise helper"
```

---

### Task 4: Degradation trajectory

**Files:**
- Create: `synth/synth/degradation.py`
- Test: `synth/tests/test_degradation.py`

**Interfaces:**
- Consumes: `CompressorInstance` (Task 2)
- Produces: `severity_at(instance: CompressorInstance, t_days: float) -> float` (result in `[0, 1]`)

- [ ] **Step 1: Write the failing test**

```python
# synth/tests/test_degradation.py
import pytest

from synth.degradation import severity_at
from synth.instance import sample_instance


def test_severity_is_zero_before_onset():
    instance = sample_instance("d1", seed=1)
    onset = instance.degradation.onset_day
    assert severity_at(instance, 0.0) == 0.0 if onset > 0 else True
    assert severity_at(instance, max(0.0, onset - 0.001)) == 0.0


def test_severity_reaches_one_at_onset_plus_duration():
    instance = sample_instance("d2", seed=2)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    assert severity_at(instance, onset + duration) == pytest.approx(1.0)


def test_severity_plateaus_past_duration():
    instance = sample_instance("d3", seed=3)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    assert severity_at(instance, onset + duration + 1000.0) == pytest.approx(1.0)


def test_severity_is_deterministic():
    instance = sample_instance("d4", seed=4)
    assert severity_at(instance, 7.3) == severity_at(instance, 7.3)


def test_severity_is_monotonically_nondecreasing():
    instance = sample_instance("d5", seed=5)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    ts = [onset + f * duration for f in (0.0, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5)]
    values = [severity_at(instance, t) for t in ts]
    assert values == sorted(values)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd synth && uv run pytest tests/test_degradation.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'synth.degradation'`

- [ ] **Step 3: Write the implementation**

```python
# synth/synth/degradation.py
"""Bearing-defect severity trajectory. Pure function of (instance, t_days) —
no RNG, no wall-clock reads, mirroring backend/app/simulator/signal.py's
determinism discipline: every timestamp is a caller-supplied argument.

Severity is a stochastic-per-instance (not fixed-day) accelerating-growth
model: 0 until the instance's randomized onset day, then an accelerating ramp
(accel_exponent > 1, sampled per instance in instance.py) to 1.0 over the
instance's randomized duration, then plateaus. Accelerating growth is
consistent with real bearing spall-growth behavior (slow initiation, faster
propagation) — see design spec §3.1.
"""
from __future__ import annotations

from synth.instance import CompressorInstance


def severity_at(instance: CompressorInstance, t_days: float) -> float:
    """Severity in [0, 1] at simulated day `t_days`."""
    d = instance.degradation
    if t_days <= d.onset_day:
        return 0.0
    elapsed = t_days - d.onset_day
    frac = min(1.0, elapsed / d.duration_days)
    return frac**d.accel_exponent
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd synth && uv run pytest tests/test_degradation.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synth/synth/degradation.py synth/tests/test_degradation.py
git commit -m "feat(synth): bearing-defect severity trajectory"
```

---

### Task 5: Catalog constants

**Files:**
- Create: `synth/synth/catalog.py`
- Test: `synth/tests/test_catalog.py`

**Interfaces:**
- Consumes: nothing
- Produces: `VIBRATION_WARNING_MM_S: float`, `VIBRATION_CRITICAL_MM_S: float`, `LINE_FREQ_HZ: float`

- [ ] **Step 1: Write the failing test**

```python
# synth/tests/test_catalog.py
from synth.catalog import LINE_FREQ_HZ, VIBRATION_CRITICAL_MM_S, VIBRATION_WARNING_MM_S


def test_thresholds_match_prd_9_2():
    assert VIBRATION_WARNING_MM_S == 4.5
    assert VIBRATION_CRITICAL_MM_S == 7.1
    assert VIBRATION_CRITICAL_MM_S > VIBRATION_WARNING_MM_S


def test_line_freq_is_israel_grid():
    assert LINE_FREQ_HZ == 50.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd synth && uv run pytest tests/test_catalog.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'synth.catalog'`

- [ ] **Step 3: Write the implementation**

```python
# synth/synth/catalog.py
"""Constants mirrored from the PRD (AU-2026-054) §9.2 and CONTEXT.md, not
imported from backend/ — this package has no runtime dependency on the
backend service (design spec §1). If these values change in the PRD/backend,
update here too; drift is a doc problem to catch in review, not something
this package can detect automatically.
"""

VIBRATION_WARNING_MM_S = 4.5  # PRD §9.2
VIBRATION_CRITICAL_MM_S = 7.1  # PRD §9.2, ISO 10816-3 Group II

LINE_FREQ_HZ = 50.0  # Israel grid frequency
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd synth && uv run pytest tests/test_catalog.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synth/synth/catalog.py synth/tests/test_catalog.py
git commit -m "feat(synth): mirrored PRD catalog constants"
```

---

### Task 6: Vibration signal model

**Files:**
- Create: `synth/synth/vibration.py`
- Test: `synth/tests/test_vibration.py`

**Interfaces:**
- Consumes: `CompressorInstance` (Task 2), `severity_at` (Task 4), `deterministic_unit_noise` (Task 3)
- Produces: `bpfo_hz(instance: CompressorInstance) -> float`, `vibration_rms_at(instance: CompressorInstance, t_days: float) -> float`

- [ ] **Step 1: Write the failing test**

```python
# synth/tests/test_vibration.py
from synth.catalog import VIBRATION_CRITICAL_MM_S
from synth.instance import sample_instance
from synth.vibration import bpfo_hz, vibration_rms_at


def test_bpfo_is_positive_and_below_ball_pass_upper_bound():
    instance = sample_instance("v1", seed=1)
    freq = bpfo_hz(instance)
    fr = instance.bearing.shaft_speed_rpm / 60.0
    assert 0.0 < freq < instance.bearing.n_balls * fr


def test_vibration_rms_at_healthy_start_is_near_baseline():
    instance = sample_instance("v2", seed=2)
    value = vibration_rms_at(instance, 0.0)
    assert abs(value - instance.vibration_baseline_mm_s) < 1.0


def test_vibration_rms_grows_with_severity():
    instance = sample_instance("v3", seed=3)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    early = vibration_rms_at(instance, onset + 0.1 * duration)
    late = vibration_rms_at(instance, onset + 0.9 * duration)
    assert late > early


def test_vibration_rms_at_full_severity_exceeds_critical_threshold():
    instance = sample_instance("v4", seed=4)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    value = vibration_rms_at(instance, onset + duration)
    assert value > VIBRATION_CRITICAL_MM_S


def test_vibration_rms_is_deterministic():
    instance = sample_instance("v5", seed=5)
    assert vibration_rms_at(instance, 3.7) == vibration_rms_at(instance, 3.7)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd synth && uv run pytest tests/test_vibration.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'synth.vibration'`

- [ ] **Step 3: Write the implementation**

```python
# synth/synth/vibration.py
"""Vibration signal: running-speed baseline + a single dominant bearing
outer-race-defect harmonic (BPFO), scaled by severity (degradation.py). v1
scope is outer-race defects only — the most common real-world bearing fault
mode, see design spec §2/§6 for why this generator starts narrow.

`_defect_rms_contribution`'s severity->amplitude mapping (6.0 * severity**1.3)
is sized to plateau at the same value (baseline 2.2 + 6.0 = 8.2 mm/s) as the
existing demo's bearing_wear storyline
(backend/app/demo/storylines.py::_bearing_wear_curve) — not derived from
that curve, but chosen so a physically-simulated instance and the existing
demo land in the same plausible range for continuity.
"""
from __future__ import annotations

import math

from synth.degradation import severity_at
from synth.instance import CompressorInstance
from synth.noise import deterministic_unit_noise


def bpfo_hz(instance: CompressorInstance) -> float:
    """Ball Pass Frequency Outer race, in Hz."""
    b = instance.bearing
    fr = b.shaft_speed_rpm / 60.0
    ratio = (b.ball_diameter_mm / b.pitch_diameter_mm) * math.cos(math.radians(b.contact_angle_deg))
    return (b.n_balls / 2.0) * fr * (1.0 - ratio)


def _defect_rms_contribution(severity: float) -> float:
    """Added RMS (mm/s) from the bearing defect at this severity."""
    return 6.0 * severity**1.3


def vibration_rms_at(instance: CompressorInstance, t_days: float) -> float:
    """Vibration RMS (mm/s) at simulated day `t_days`. Pure function."""
    severity = severity_at(instance, t_days)
    defect_rms = _defect_rms_contribution(severity)
    noise = 0.15 * deterministic_unit_noise(instance.instance_id, t_days, "vibration")
    baseline = instance.vibration_baseline_mm_s + defect_rms
    return max(0.0, baseline + noise)
```

**Correction note (post-Task-6-implementation):** the plan originally specified
`math.sqrt(baseline**2 + defect_rms**2)` here, which contradicts this same
docstring's stated calibration target (linear `2.2 + 6.0 = 8.2`) —
`sqrt(2.2**2 + 6.0**2) ≈ 6.39`, which would never reliably clear the 7.1
critical threshold this task's own test asserts. Task 6's implementer caught
this and fixed it to the linear sum shown above, matching the documented
intent. Ruling: the linear-sum fix is correct and is now the plan's binding
code — see the SDD ledger for this ruling.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd synth && uv run pytest tests/test_vibration.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synth/synth/vibration.py synth/tests/test_vibration.py
git commit -m "feat(synth): vibration signal model (BPFO + severity-scaled RMS)"
```

---

### Task 7: Motor current signal + MCSA sidebands

**Files:**
- Create: `synth/synth/current.py`
- Test: `synth/tests/test_current.py`

**Interfaces:**
- Consumes: `CompressorInstance` (Task 2), `severity_at` (Task 4), `bpfo_hz` (Task 6), `LINE_FREQ_HZ` (Task 5), `deterministic_noise_vector` (Task 3)
- Produces: `fundamental_current_amps(instance: CompressorInstance) -> float`, `current_waveform_at(instance: CompressorInstance, t_days: float, *, duration_s: float = 0.5, sample_rate_hz: float = 2000.0) -> np.ndarray`

- [ ] **Step 1: Write the failing test**

```python
# synth/tests/test_current.py
import numpy as np

from synth.catalog import LINE_FREQ_HZ
from synth.current import current_waveform_at, fundamental_current_amps
from synth.instance import sample_instance
from synth.vibration import bpfo_hz


def _band_power(waveform, sample_rate_hz, target_hz, tolerance_hz=2.0):
    n = len(waveform)
    spectrum = np.abs(np.fft.rfft(waveform))
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)
    window = (freqs > target_hz - tolerance_hz) & (freqs < target_hz + tolerance_hz)
    return spectrum[window].max() if window.any() else 0.0


def test_fundamental_current_amps_matches_nameplate_formula():
    instance = sample_instance("c1", seed=1)
    expected = instance.motor.rated_power_w / (
        3**0.5 * instance.motor.line_voltage_v * instance.motor.power_factor
    )
    assert fundamental_current_amps(instance) == expected


def test_healthy_current_has_no_significant_sideband():
    instance = sample_instance("c2", seed=2)
    onset = instance.degradation.onset_day
    waveform = current_waveform_at(instance, max(0.0, onset - 5.0), sample_rate_hz=2000.0)
    f_defect = bpfo_hz(instance)
    sideband_power = _band_power(waveform, 2000.0, LINE_FREQ_HZ + f_defect)
    fundamental_power = _band_power(waveform, 2000.0, LINE_FREQ_HZ)
    assert sideband_power < 0.05 * fundamental_power


def test_faulted_current_shows_sideband_at_line_plus_defect_freq():
    instance = sample_instance("c3", seed=3)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    waveform = current_waveform_at(instance, onset + duration, sample_rate_hz=2000.0)
    f_defect = bpfo_hz(instance)
    sideband_power = _band_power(waveform, 2000.0, LINE_FREQ_HZ + f_defect)
    fundamental_power = _band_power(waveform, 2000.0, LINE_FREQ_HZ)
    assert sideband_power > 0.005 * fundamental_power


def test_current_waveform_is_deterministic():
    instance = sample_instance("c4", seed=4)
    a = current_waveform_at(instance, 3.7)
    b = current_waveform_at(instance, 3.7)
    np.testing.assert_array_equal(a, b)


def test_current_waveform_length_matches_duration_and_sample_rate():
    instance = sample_instance("c5", seed=5)
    waveform = current_waveform_at(instance, 1.0, duration_s=0.5, sample_rate_hz=2000.0)
    assert len(waveform) == 1000
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd synth && uv run pytest tests/test_current.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'synth.current'`

- [ ] **Step 3: Write the implementation**

```python
# synth/synth/current.py
"""Motor line-current waveform: 50Hz fundamental + amplitude-modulated
sidebands at f_line +/- BPFO, sideband amplitude scaled by severity (MCSA
theory — design spec §3.2/§6). Sideband-to-fundamental ratio at full severity
is deliberately modest (per-instance `sideband_modulation_depth`, 1-3%),
order-of-magnitude consistent with published MCSA sideband levels (typically
-30 to -50dB below the fundamental for pronounced bearing faults) —
illustrative, not a precise calibration; real calibration is part of ADR
0003's sim2real validation (docs/adr/0003-nilm-fault-detection-strategy.md),
not asserted here.
"""
from __future__ import annotations

import math

import numpy as np

from synth.catalog import LINE_FREQ_HZ
from synth.degradation import severity_at
from synth.instance import CompressorInstance
from synth.noise import deterministic_noise_vector
from synth.vibration import bpfo_hz


def fundamental_current_amps(instance: CompressorInstance) -> float:
    """Steady-state line current magnitude from the motor's nameplate (3-phase)."""
    m = instance.motor
    return m.rated_power_w / (math.sqrt(3) * m.line_voltage_v * m.power_factor)


def current_waveform_at(
    instance: CompressorInstance,
    t_days: float,
    *,
    duration_s: float = 0.5,
    sample_rate_hz: float = 2000.0,
) -> np.ndarray:
    """A short current-waveform snippet (amps) at simulated day `t_days`.

    Represents what a periodic MCSA capture would record: `duration_s`
    seconds at `sample_rate_hz`, reflecting the severity state frozen at
    `t_days` (the snippet is short relative to the degradation timescale —
    days — so treating severity as constant across one snippet is valid).
    Includes ~1% RMS sensor/measurement noise so a downstream separability
    check (Task 9) has a genuine noise floor to detect the sideband against,
    rather than a noiseless signal where any nonzero severity is trivially
    "separable."
    """
    severity = severity_at(instance, t_days)
    i_fund = fundamental_current_amps(instance)
    f_defect = bpfo_hz(instance)
    n_samples = int(round(duration_s * sample_rate_hz))
    tt = np.arange(n_samples) / sample_rate_hz

    waveform = i_fund * np.sin(2 * math.pi * LINE_FREQ_HZ * tt)
    sideband_amp = i_fund * instance.sideband_modulation_depth * severity
    if sideband_amp > 0.0:
        waveform = waveform + sideband_amp * np.sin(2 * math.pi * (LINE_FREQ_HZ + f_defect) * tt)
        waveform = waveform + sideband_amp * np.sin(2 * math.pi * (LINE_FREQ_HZ - f_defect) * tt)

    noise_std = 0.01 * i_fund
    waveform = waveform + deterministic_noise_vector(
        instance.instance_id, t_days, "current", n_samples, noise_std
    )
    return waveform
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd synth && uv run pytest tests/test_current.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synth/synth/current.py synth/tests/test_current.py
git commit -m "feat(synth): motor current waveform with MCSA bearing-defect sidebands"
```

---

### Task 8: NILM aggregate composition

**Files:**
- Create: `synth/synth/compose.py`
- Test: `synth/tests/test_compose.py`

**Interfaces:**
- Consumes: `CompressorInstance` (Task 2), `current_waveform_at` (Task 7), `LINE_FREQ_HZ` (Task 5)
- Produces: `AggregateSample` (frozen dataclass: `t_days: float`, `compressor_current: np.ndarray`, `background_current: np.ndarray`, `aggregate_current: np.ndarray`), `compose_aggregate(instance: CompressorInstance, t_days: float, *, background_base_amps: float = 40.0, background_daily_amp_amps: float = 15.0, duration_s: float = 0.5, sample_rate_hz: float = 2000.0) -> AggregateSample`

- [ ] **Step 1: Write the failing test**

```python
# synth/tests/test_compose.py
import numpy as np

from synth.compose import _background_amplitude_amps, compose_aggregate
from synth.instance import sample_instance


def test_aggregate_equals_sum_of_components():
    instance = sample_instance("a1", seed=1)
    sample = compose_aggregate(instance, 3.0)
    np.testing.assert_allclose(
        sample.aggregate_current,
        sample.compressor_current + sample.background_current,
    )


def test_background_current_is_distinct_from_compressor_current():
    instance = sample_instance("a2", seed=2)
    sample = compose_aggregate(instance, 3.0)
    assert not np.allclose(sample.background_current, sample.compressor_current)


def test_aggregate_is_deterministic():
    instance = sample_instance("a3", seed=3)
    s1 = compose_aggregate(instance, 3.0)
    s2 = compose_aggregate(instance, 3.0)
    np.testing.assert_array_equal(s1.aggregate_current, s2.aggregate_current)


def test_background_amplitude_higher_during_business_hours():
    night = _background_amplitude_amps(0.0, base_amps=40.0, daily_amp_amps=15.0)  # midnight
    business = _background_amplitude_amps(0.5, base_amps=40.0, daily_amp_amps=15.0)  # noon
    assert business > night
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd synth && uv run pytest tests/test_compose.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'synth.compose'`

- [ ] **Step 3: Write the implementation**

```python
# synth/synth/compose.py
"""NILM aggregate composition: sum the compressor's current with a
background-load model, producing a synthetic panel-level aggregate current —
mirroring how the real signal physically arises (design spec §3.3), instead
of curve-fitting the aggregate directly. Retains per-load ground truth
alongside the aggregate — the point of this module, per ADR 0003
(docs/adr/0003-nilm-fault-detection-strategy.md).

The background load (everything on the panel besides this compressor) is a
simplified stochastic/daily-cycle stand-in at v1, not individually
physically modeled per appliance — see design spec §3.3 for why that's
explicitly deferred.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from synth.catalog import LINE_FREQ_HZ
from synth.current import current_waveform_at
from synth.instance import CompressorInstance


@dataclass(frozen=True)
class AggregateSample:
    t_days: float
    compressor_current: np.ndarray
    background_current: np.ndarray
    aggregate_current: np.ndarray


def _background_amplitude_amps(t_days: float, base_amps: float, daily_amp_amps: float) -> float:
    """Business-hours-shaped background load amplitude (bump centered on
    09:00-17:00), a simplified stand-in for the rest of the panel's loads.
    """
    hour_of_day = (t_days * 24.0) % 24.0
    bump = 0.5 * (math.tanh((hour_of_day - 8.5) * 1.2) - math.tanh((hour_of_day - 17.5) * 1.2))
    return base_amps + daily_amp_amps * bump


def compose_aggregate(
    instance: CompressorInstance,
    t_days: float,
    *,
    background_base_amps: float = 40.0,
    background_daily_amp_amps: float = 15.0,
    duration_s: float = 0.5,
    sample_rate_hz: float = 2000.0,
) -> AggregateSample:
    """Sum the compressor's current with a background-load waveform at `t_days`."""
    compressor_current = current_waveform_at(
        instance, t_days, duration_s=duration_s, sample_rate_hz=sample_rate_hz
    )
    n_samples = len(compressor_current)
    tt = np.arange(n_samples) / sample_rate_hz
    background_amp = _background_amplitude_amps(
        t_days, background_base_amps, background_daily_amp_amps
    )
    background_current = background_amp * np.sin(2 * math.pi * LINE_FREQ_HZ * tt)
    aggregate = compressor_current + background_current
    return AggregateSample(
        t_days=t_days,
        compressor_current=compressor_current,
        background_current=background_current,
        aggregate_current=aggregate,
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd synth && uv run pytest tests/test_compose.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synth/synth/compose.py synth/tests/test_compose.py
git commit -m "feat(synth): NILM aggregate composition"
```

---

### Task 9: Signal-separability validation harness

**Files:**
- Create: `synth/synth/separability.py`
- Test: `synth/tests/test_separability.py`

**Interfaces:**
- Consumes: `CompressorInstance` (Task 2), `AggregateSample`/`compose_aggregate` (Task 8), `bpfo_hz` (Task 6), `LINE_FREQ_HZ` (Task 5)
- Produces: `SeparabilityResult` (frozen dataclass: `sideband_freq_hz: float`, `sideband_power: float`, `noise_floor_power: float`, `snr: float`, `separable: bool`), `evaluate_separability(instance: CompressorInstance, sample: AggregateSample, *, sample_rate_hz: float = 2000.0, bandwidth_hz: float = 2.0, snr_threshold: float = 3.0) -> SeparabilityResult`

- [ ] **Step 1: Write the failing test**

```python
# synth/tests/test_separability.py
from synth.compose import compose_aggregate
from synth.instance import sample_instance
from synth.separability import evaluate_separability


def test_healthy_instance_is_not_separable():
    instance = sample_instance("s1", seed=1)
    onset = instance.degradation.onset_day
    sample = compose_aggregate(instance, max(0.0, onset - 5.0))
    result = evaluate_separability(instance, sample)
    assert not result.separable


def test_fully_degraded_instance_is_separable():
    instance = sample_instance("s2", seed=2)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    sample = compose_aggregate(instance, onset + duration)
    result = evaluate_separability(instance, sample)
    assert result.separable
    assert result.snr >= 3.0


def test_snr_increases_with_severity():
    instance = sample_instance("s3", seed=3)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    early = compose_aggregate(instance, onset + 0.1 * duration)
    late = compose_aggregate(instance, onset + 0.9 * duration)
    early_result = evaluate_separability(instance, early)
    late_result = evaluate_separability(instance, late)
    assert late_result.snr > early_result.snr
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd synth && uv run pytest tests/test_separability.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'synth.separability'`

- [ ] **Step 3: Write the implementation**

```python
# synth/synth/separability.py
"""Signal-separability validation: is the compressor's fault signature
actually recoverable from the aggregate it's summed into (design spec §3.5,
ADR 0003 docs/adr/0003-nilm-fault-detection-strategy.md)? Not just "is the
aggregate plausible" — an explicit, measurable detectability check.

Method: spectral SNR at the known sideband frequency versus the average
power of the rest of the spectrum (excluding the fundamental and both known
sideband bins, so the "noise floor" estimate can't be contaminated by the
signal bands themselves regardless of how large BPFO is for a given
instance). This is a baseline metric, not a full disaggregation model — it
quantifies whether the frequency-domain evidence a disaggregation model
would need is actually present above the noise floor. This is also the
software-side counterpart to the physical arduino experiment plan (separate
Todoist task) — the eventual sim2real step re-runs this same method against
real arduino-collected aggregate current data.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from synth.catalog import LINE_FREQ_HZ
from synth.compose import AggregateSample
from synth.instance import CompressorInstance
from synth.vibration import bpfo_hz


@dataclass(frozen=True)
class SeparabilityResult:
    sideband_freq_hz: float
    sideband_power: float
    noise_floor_power: float
    snr: float
    separable: bool


def _band_power(waveform: np.ndarray, sample_rate_hz: float, center_hz: float, bandwidth_hz: float) -> float:
    n = len(waveform)
    spectrum = np.abs(np.fft.rfft(waveform)) ** 2
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)
    window = (freqs >= center_hz - bandwidth_hz / 2) & (freqs <= center_hz + bandwidth_hz / 2)
    return float(spectrum[window].sum()) if window.any() else 0.0


def _mean_power_excluding_bands(
    waveform: np.ndarray, sample_rate_hz: float, excluded_bands: list[tuple[float, float]]
) -> float:
    n = len(waveform)
    spectrum = np.abs(np.fft.rfft(waveform)) ** 2
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)
    mask = np.ones_like(freqs, dtype=bool)
    for center, bandwidth in excluded_bands:
        mask &= ~((freqs >= center - bandwidth / 2) & (freqs <= center + bandwidth / 2))
    remaining = spectrum[mask]
    return float(remaining.mean()) if remaining.size else 0.0


def evaluate_separability(
    instance: CompressorInstance,
    sample: AggregateSample,
    *,
    sample_rate_hz: float = 2000.0,
    bandwidth_hz: float = 2.0,
    snr_threshold: float = 3.0,
) -> SeparabilityResult:
    """Is the compressor's sideband detectable in the composed aggregate?"""
    f_defect = bpfo_hz(instance)
    sideband_freq = LINE_FREQ_HZ + f_defect
    lower_sideband_freq = LINE_FREQ_HZ - f_defect

    sideband_power = _band_power(sample.aggregate_current, sample_rate_hz, sideband_freq, bandwidth_hz)
    excluded_bands = [
        (LINE_FREQ_HZ, bandwidth_hz),
        (sideband_freq, bandwidth_hz),
        (lower_sideband_freq, bandwidth_hz),
    ]
    noise_floor_power = _mean_power_excluding_bands(
        sample.aggregate_current, sample_rate_hz, excluded_bands
    )
    snr = sideband_power / noise_floor_power if noise_floor_power > 0 else float("inf")
    return SeparabilityResult(
        sideband_freq_hz=sideband_freq,
        sideband_power=sideband_power,
        noise_floor_power=noise_floor_power,
        snr=snr,
        separable=snr >= snr_threshold,
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd synth && uv run pytest tests/test_separability.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synth/synth/separability.py synth/tests/test_separability.py
git commit -m "feat(synth): signal-separability validation harness"
```

---

### Task 10: Derived labels

**Files:**
- Create: `synth/synth/labels.py`
- Test: `synth/tests/test_labels.py`

**Interfaces:**
- Consumes: `CompressorInstance` (Task 2), `severity_at` (Task 4), `vibration_rms_at` (Task 6), `VIBRATION_WARNING_MM_S`/`VIBRATION_CRITICAL_MM_S` (Task 5)
- Produces: `Labels` (frozen dataclass: `fault_type: str`, `severity: float`, `threshold_state: str`, `rul_days: float | None`), `labels_at(instance: CompressorInstance, t_days: float) -> Labels`

- [ ] **Step 1: Write the failing test**

```python
# synth/tests/test_labels.py
import pytest

from synth.instance import sample_instance
from synth.labels import labels_at


def test_healthy_before_onset():
    instance = sample_instance("l1", seed=1)
    labels = labels_at(instance, max(0.0, instance.degradation.onset_day - 1.0))
    assert labels.fault_type == "healthy"
    assert labels.severity == 0.0
    assert labels.threshold_state == "healthy"
    assert labels.rul_days is not None
    assert labels.rul_days > 0


def test_bearing_wear_and_critical_at_full_severity():
    instance = sample_instance("l2", seed=2)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    labels = labels_at(instance, onset + duration)
    assert labels.fault_type == "bearing_wear"
    assert labels.severity == pytest.approx(1.0)
    assert labels.threshold_state == "critical"
    assert labels.rul_days is None


def test_rul_decreases_as_time_approaches_critical():
    instance = sample_instance("l3", seed=3)
    onset = instance.degradation.onset_day
    early = labels_at(instance, onset)
    later = labels_at(instance, onset + 0.5)
    assert early.rul_days is not None
    assert later.rul_days is not None
    assert later.rul_days < early.rul_days


def test_labels_are_deterministic():
    instance = sample_instance("l4", seed=4)
    assert labels_at(instance, 5.0) == labels_at(instance, 5.0)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd synth && uv run pytest tests/test_labels.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'synth.labels'`

- [ ] **Step 3: Write the implementation**

```python
# synth/synth/labels.py
"""Derived labels: fault-type, RUL, and threshold-state, all computed as
views of one canonical ground-truth severity trajectory (design spec §3.4) —
not separately authored per label type.
"""
from __future__ import annotations

from dataclasses import dataclass

from synth.catalog import VIBRATION_CRITICAL_MM_S, VIBRATION_WARNING_MM_S
from synth.degradation import severity_at
from synth.instance import CompressorInstance
from synth.vibration import vibration_rms_at


@dataclass(frozen=True)
class Labels:
    fault_type: str  # "healthy" | "bearing_wear"
    severity: float
    threshold_state: str  # "healthy" | "warning" | "critical"
    rul_days: float | None


def _threshold_state(vibration_rms: float) -> str:
    if vibration_rms >= VIBRATION_CRITICAL_MM_S:
        return "critical"
    if vibration_rms >= VIBRATION_WARNING_MM_S:
        return "warning"
    return "healthy"


def _rul_days(instance: CompressorInstance, t_days: float) -> float | None:
    """Simulated days from `t_days` until vibration_rms crosses the critical
    threshold, found by direct search over the known future trajectory
    (0.1-day step; adequate since degradation.py's severity curve is smooth).
    Returns None if already at/past critical, or if critical is never
    reached within a 2-year search horizon (shouldn't happen given
    instance.py's onset/duration sampling ranges, but returning None rather
    than raising keeps this function total).
    """
    current = vibration_rms_at(instance, t_days)
    if current >= VIBRATION_CRITICAL_MM_S:
        return None
    horizon_days = t_days + 730.0
    step = 0.1
    probe = t_days
    while probe <= horizon_days:
        if vibration_rms_at(instance, probe) >= VIBRATION_CRITICAL_MM_S:
            return probe - t_days
        probe += step
    return None


def labels_at(instance: CompressorInstance, t_days: float) -> Labels:
    """All label views for `instance` at `t_days`. Pure function."""
    severity = severity_at(instance, t_days)
    vibration_rms = vibration_rms_at(instance, t_days)
    return Labels(
        fault_type="healthy" if severity == 0.0 else "bearing_wear",
        severity=severity,
        threshold_state=_threshold_state(vibration_rms),
        rul_days=_rul_days(instance, t_days),
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd synth && uv run pytest tests/test_labels.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synth/synth/labels.py synth/tests/test_labels.py
git commit -m "feat(synth): derived labels as views of one severity trajectory"
```

---

### Task 11: Bulk export pipeline

**Files:**
- Create: `synth/synth/export.py`
- Test: `synth/tests/test_export.py`

**Interfaces:**
- Consumes: `sample_instance` (Task 2), `vibration_rms_at` (Task 6), `labels_at`/`Labels` (Task 10)
- Produces: `generate_dataset(n_instances: int, sample_times_days: list[float], *, base_seed: int = 0) -> pandas.DataFrame`, `export_dataset(df: pandas.DataFrame, path: str) -> None`

- [ ] **Step 1: Write the failing test**

```python
# synth/tests/test_export.py
import pandas as pd

from synth.export import export_dataset, generate_dataset


def test_generate_dataset_has_one_row_per_instance_per_timestamp():
    df = generate_dataset(n_instances=3, sample_times_days=[0.0, 5.0, 10.0])
    assert len(df) == 9
    assert set(df["instance_id"].unique()) == {
        "compressor-00000",
        "compressor-00001",
        "compressor-00002",
    }


def test_generate_dataset_has_expected_columns():
    df = generate_dataset(n_instances=1, sample_times_days=[0.0])
    expected = {
        "instance_id",
        "t_days",
        "vibration_rms_mm_s",
        "fault_type",
        "severity",
        "threshold_state",
        "rul_days",
    }
    assert expected.issubset(df.columns)


def test_generate_dataset_is_deterministic_given_base_seed():
    df1 = generate_dataset(n_instances=2, sample_times_days=[0.0, 3.0], base_seed=42)
    df2 = generate_dataset(n_instances=2, sample_times_days=[0.0, 3.0], base_seed=42)
    pd.testing.assert_frame_equal(df1, df2)


def test_export_dataset_writes_readable_parquet(tmp_path):
    df = generate_dataset(n_instances=2, sample_times_days=[0.0, 5.0])
    out = tmp_path / "dataset.parquet"
    export_dataset(df, str(out))
    assert out.exists()
    read_back = pd.read_parquet(out)
    pd.testing.assert_frame_equal(read_back, df)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd synth && uv run pytest tests/test_export.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'synth.export'`

- [ ] **Step 3: Write the implementation**

```python
# synth/synth/export.py
"""Bulk vectorized generation across many randomized instances x time
samples, exported to Parquet with feature + label columns (design spec §3.6).
"""
from __future__ import annotations

import pandas as pd

from synth.instance import sample_instance
from synth.labels import labels_at
from synth.vibration import vibration_rms_at


def generate_dataset(
    n_instances: int,
    sample_times_days: list[float],
    *,
    base_seed: int = 0,
) -> pd.DataFrame:
    """One row per (instance, t_days): vibration_rms feature + derived labels.

    v1's feature set is the scalar vibration_rms (matching the existing
    product's own parameter, so labels stay directly comparable to what the
    live deterministic engine computes — design spec §3.4). Raw
    current-waveform export is a natural extension
    (current.current_waveform_at is already available per-row) but is not
    included in v1 to keep row size small for bulk pretraining; add a
    waveform column here once the ML/DL experiments framework task defines
    what input shape it wants.
    """
    rows = []
    for i in range(n_instances):
        instance_id = f"compressor-{i:05d}"
        instance = sample_instance(instance_id, seed=base_seed + i)
        for t_days in sample_times_days:
            labels = labels_at(instance, t_days)
            rows.append(
                {
                    "instance_id": instance_id,
                    "t_days": t_days,
                    "vibration_rms_mm_s": vibration_rms_at(instance, t_days),
                    "fault_type": labels.fault_type,
                    "severity": labels.severity,
                    "threshold_state": labels.threshold_state,
                    "rul_days": labels.rul_days,
                }
            )
    return pd.DataFrame(rows)


def export_dataset(df: pd.DataFrame, path: str) -> None:
    df.to_parquet(path, index=False)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd synth && uv run pytest tests/test_export.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add synth/synth/export.py synth/tests/test_export.py
git commit -m "feat(synth): bulk export pipeline to Parquet"
```

---

### Task 12: Full-suite verification + ruff

**Files:** none created — verification only.

**Interfaces:**
- Consumes: everything from Tasks 1-11
- Produces: nothing new; confirms the package is internally consistent end to end

- [ ] **Step 1: Run the full test suite**

Run: `cd synth && uv run pytest -v`
Expected: all tests from Tasks 1-11 PASS

- [ ] **Step 2: Run ruff**

Run: `cd synth && uv run ruff check .`
Expected: no errors (fix any import-order/lint issues found; re-run until clean)

- [ ] **Step 3: Commit if ruff required fixes**

```bash
git add synth/
git commit -m "chore(synth): ruff cleanup"
```

(Skip this step if ruff found nothing to fix.)

---

## Self-review notes (for whoever executes this plan)

- **Spec coverage:** §3.1 degradation → Task 4; §3.2 signal synthesis → Tasks 6-7; §3.3 NILM composition → Task 8; §3.4 labels → Task 10; §3.5 separability → Task 9; §3.6 bulk export → Task 11; §1 mirrored constants/no backend import → Task 5 + Global Constraints. §4 (streaming, not built) and §7 (out of scope) are deliberately not tasks.
- **Not built here, by design:** panel/UPS/environment models, streaming-mode wiring into `app/simulator`, any actual disaggregation *model* (only the separability *metric*). See design spec §7.
- **Follow-up once this plan lands:** update the Todoist subtasks under "Build a synthetic data generator" (id:6hGqrx7JFrmmx74x) to reflect what's now built, and hand the resulting `synth/` package's `export.generate_dataset` output to whoever builds the ML/DL experiments framework task.
