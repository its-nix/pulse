"""Noise pattern engines for adding realistic sensor noise."""

import random
from datetime import datetime

from pydantic import Field

from building_sensors.patterns.base import PatternConfig, PatternEngine


class GaussianNoiseConfig(PatternConfig):
    """Configuration for Gaussian noise pattern."""

    std_factor: float = Field(
        default=0.02,
        ge=0.0,
        le=0.5,
        description="Standard deviation as a factor of the value (0.02 = 2%)",
    )
    seed: int | None = Field(
        default=None,
        description="Random seed for reproducibility",
    )


class GaussianNoise(PatternEngine):
    """Adds Gaussian (normal) noise to sensor values.

    The noise standard deviation is proportional to the base value,
    creating realistic measurement noise that scales with signal magnitude.

    Useful for:
    - Simulating sensor measurement uncertainty
    - Adding realism to otherwise smooth patterns
    """

    def __init__(self, config: GaussianNoiseConfig | None = None) -> None:
        self._noise_config = config or GaussianNoiseConfig()
        super().__init__(self._noise_config)
        self._rng = random.Random(self._noise_config.seed)

    @property
    def pattern_type(self) -> str:
        return "gaussian_noise"

    def compute_factor(self, timestamp: datetime) -> float:
        """Compute a multiplicative noise factor.

        Returns a factor centered around 1.0 with Gaussian distribution.
        """
        noise = self._rng.gauss(0, self._noise_config.std_factor)
        return 1.0 + noise

    def reset(self) -> None:
        """Reset the random number generator."""
        if self._noise_config.seed is not None:
            self._rng = random.Random(self._noise_config.seed)


class RandomWalkConfig(PatternConfig):
    """Configuration for random walk pattern."""

    step_size: float = Field(
        default=0.01,
        ge=0.0,
        le=0.1,
        description="Maximum step size per reading as factor (0.01 = 1%)",
    )
    mean_reversion: float = Field(
        default=0.1,
        ge=0.0,
        le=1.0,
        description="Mean reversion strength (0=none, 1=strong)",
    )
    bounds: tuple[float, float] = Field(
        default=(0.8, 1.2),
        description="Min/max factor bounds",
    )
    seed: int | None = Field(
        default=None,
        description="Random seed for reproducibility",
    )


class RandomWalk(PatternEngine):
    """Random walk pattern with mean reversion.

    Creates a wandering pattern that drifts randomly but tends to
    return toward a neutral value (1.0). Useful for modeling
    gradual sensor drift or environmental variations.

    Useful for:
    - Simulating sensor calibration drift
    - Environmental variations (temperature in a zone)
    - Long-term trends
    """

    def __init__(self, config: RandomWalkConfig | None = None) -> None:
        self._walk_config = config or RandomWalkConfig()
        super().__init__(self._walk_config)
        self._rng = random.Random(self._walk_config.seed)
        self._current_factor: float = 1.0

    @property
    def pattern_type(self) -> str:
        return "random_walk"

    def compute_factor(self, timestamp: datetime) -> float:
        """Compute the next factor in the random walk."""
        # Random step
        step = self._rng.uniform(
            -self._walk_config.step_size, self._walk_config.step_size
        )

        # Mean reversion toward 1.0
        reversion = (1.0 - self._current_factor) * self._walk_config.mean_reversion

        # Update factor
        self._current_factor += step + reversion

        # Clamp to bounds
        min_bound, max_bound = self._walk_config.bounds
        self._current_factor = max(min_bound, min(max_bound, self._current_factor))

        return self._current_factor

    def reset(self) -> None:
        """Reset the random walk to neutral."""
        self._current_factor = 1.0
        if self._walk_config.seed is not None:
            self._rng = random.Random(self._walk_config.seed)


class BrownianNoiseConfig(PatternConfig):
    """Configuration for Brownian noise (1/f^2 noise)."""

    volatility: float = Field(
        default=0.005,
        ge=0.0,
        le=0.1,
        description="Volatility of the Brownian motion",
    )
    decay: float = Field(
        default=0.02,
        ge=0.0,
        le=0.5,
        description="Decay rate toward neutral",
    )
    seed: int | None = Field(
        default=None,
        description="Random seed for reproducibility",
    )


class BrownianNoise(PatternEngine):
    """Brownian noise (1/f^2 red noise) pattern.

    Creates smooth, slowly-varying noise that maintains temporal
    correlation. More realistic than white noise for many physical
    processes.

    Useful for:
    - Environmental sensor readings
    - Pressure variations
    - Temperature fluctuations
    """

    def __init__(self, config: BrownianNoiseConfig | None = None) -> None:
        self._brown_config = config or BrownianNoiseConfig()
        super().__init__(self._brown_config)
        self._rng = random.Random(self._brown_config.seed)
        self._state: float = 0.0

    @property
    def pattern_type(self) -> str:
        return "brownian_noise"

    def compute_factor(self, timestamp: datetime) -> float:
        """Compute the Brownian noise factor."""
        # Wiener process with decay
        increment = self._rng.gauss(0, self._brown_config.volatility)
        self._state = (1 - self._brown_config.decay) * self._state + increment

        return 1.0 + self._state

    def reset(self) -> None:
        """Reset the Brownian state."""
        self._state = 0.0
        if self._brown_config.seed is not None:
            self._rng = random.Random(self._brown_config.seed)
