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
