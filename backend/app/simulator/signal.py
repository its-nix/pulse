"""Deterministic synthetic signal model. Pure functions — no RNG state (spec §4.1)."""

import hashlib
import math
from datetime import datetime, timedelta

from app.simulator.catalog import PARAMS

_IL_OFFSET = timedelta(hours=2)  # fixed offset; DST ignored for v0.1 demo purposes


def _unit_noise(point_id: int, ts: datetime, seed: int) -> float:
    """Deterministic ~N(0,1) in [-3,3] from a blake2b hash of (point, minute, seed)."""
    minute = int(ts.timestamp() // 60)
    h = hashlib.blake2b(f"{point_id}:{minute}:{seed}".encode(), digest_size=8).digest()
    u = int.from_bytes(h, "big") / 2**64            # uniform [0,1)
    # inverse-CDF-ish via sum of 3 uniforms (Irwin-Hall), centered and scaled
    h2 = hashlib.blake2b(f"{seed}:{minute}:{point_id}".encode(), digest_size=8).digest()
    u2 = int.from_bytes(h2, "big") / 2**64
    z = (u + u2 - 1.0) * 3.0                        # triangular in [-3,3], std≈1.22→ok
    return max(-3.0, min(3.0, z))


def _daily_shape(ts: datetime) -> float:
    """0 at night, ~1 during 09:00-17:00 Israel time, smooth edges."""
    local = ts + _IL_OFFSET
    hour = local.hour + local.minute / 60
    return 0.5 * (math.tanh((hour - 8.5) * 1.2) - math.tanh((hour - 17.5) * 1.2))


def _weekend_factor(ts: datetime) -> float:
    """1 on Fri/Sat (Israeli weekend), else 0."""
    local = ts + _IL_OFFSET
    return 1.0 if local.weekday() in (4, 5) else 0.0


def value_at(point_id: int, parameter: str, nominal: float, ts: datetime, seed: int) -> float:
    spec = PARAMS[parameter]
    value = (
        nominal
        + spec.daily_amp * _daily_shape(ts)
        + spec.weekly_amp * _weekend_factor(ts)
        + spec.noise_std * _unit_noise(point_id, ts, seed)
    )
    return round(max(0.0, value), spec.decimals)


def batch_values(points: list[tuple[int, str, float]], ts: datetime, seed: int) -> list[float]:
    return [value_at(pid, param, nominal, ts, seed) for pid, param, nominal in points]
