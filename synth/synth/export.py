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
                    # Nullable: None once the critical crossing is in the past,
                    # and always None for instances whose trajectory plateaus
                    # below critical. `reaches_critical` tells the two apart —
                    # see labels.Labels.
                    "rul_days": labels.rul_days,
                    "reaches_critical": labels.reaches_critical,
                }
            )
    return pd.DataFrame(rows)


def export_dataset(df: pd.DataFrame, path: str) -> None:
    df.to_parquet(path, index=False)
