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
