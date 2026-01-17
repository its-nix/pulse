"""Concrete anomaly type implementations."""

import math
import random
from datetime import datetime

from pydantic import Field

from building_sensors.anomalies.base import AnomalyConfig, AnomalyInjector
from building_sensors.core.types import AnomalyType


class SpikeAnomalyConfig(AnomalyConfig):
    """Configuration for spike anomaly."""

    spike_multiplier: float = Field(
        default=3.0,
        ge=1.0,
        le=10.0,
        description="Multiplier applied to value during spike",
    )
    spike_direction: str = Field(
        default="up",
        pattern="^(up|down|random)$",
        description="Direction of spike (up, down, or random)",
    )


class SpikeAnomaly(AnomalyInjector):
    """Sudden spike in sensor values.

    Simulates:
    - Electrical surges
    - Pressure spikes
    - Temperature spikes from equipment failure
    """

    def __init__(self, config: SpikeAnomalyConfig | None = None) -> None:
        self._spike_config = config or SpikeAnomalyConfig()
        super().__init__(self._spike_config)

    @property
    def anomaly_type(self) -> AnomalyType:
        return AnomalyType.SPIKE

    def _apply_anomaly(self, value: float, timestamp: datetime) -> float:
        multiplier = self._spike_config.spike_multiplier * self._config.magnitude

        direction = self._spike_config.spike_direction
        if direction == "random":
            direction = random.choice(["up", "down"])

        if direction == "down":
            return value / multiplier
        return value * multiplier


class DriftAnomalyConfig(AnomalyConfig):
    """Configuration for drift anomaly."""

    drift_rate: float = Field(
        default=0.01,
        ge=0.0,
        le=1.0,
        description="Drift rate per second as factor of value",
    )
    direction: str = Field(
        default="up",
        pattern="^(up|down)$",
        description="Drift direction",
    )
    max_drift: float = Field(
        default=0.5,
        ge=0.0,
        le=2.0,
        description="Maximum drift as factor of original value",
    )


class DriftAnomaly(AnomalyInjector):
    """Gradual drift in sensor values over time.

    Simulates:
    - Sensor calibration drift
    - Pipe leaks (increasing flow)
    - Equipment degradation
    """

    def __init__(self, config: DriftAnomalyConfig | None = None) -> None:
        self._drift_config = config or DriftAnomalyConfig()
        super().__init__(self._drift_config)
        self._initial_value: float | None = None

    @property
    def anomaly_type(self) -> AnomalyType:
        return AnomalyType.DRIFT

    def reset(self) -> None:
        super().reset()
        self._initial_value = None

    def _apply_anomaly(self, value: float, timestamp: datetime) -> float:
        if self._activated_at is None:
            return value

        # Capture initial value on first application
        if self._initial_value is None:
            self._initial_value = value

        # Calculate elapsed time since start
        elapsed = (timestamp - self._activated_at).total_seconds()
        elapsed -= self._config.start_delay_seconds
        if elapsed < 0:
            return value

        # Calculate drift
        drift_factor = (
            self._drift_config.drift_rate * elapsed * self._config.magnitude
        )

        # Cap at max drift
        drift_factor = min(drift_factor, self._drift_config.max_drift)

        # Apply direction
        if self._drift_config.direction == "down":
            return value * (1 - drift_factor)
        return value * (1 + drift_factor)


class DropoutAnomalyConfig(AnomalyConfig):
    """Configuration for dropout anomaly."""

    dropout_behavior: str = Field(
        default="last_value",
        pattern="^(last_value|zero|nan|fixed)$",
        description="What value to return during dropout",
    )
    fixed_value: float = Field(
        default=0.0,
        description="Fixed value to return if dropout_behavior is 'fixed'",
    )
    intermittent: bool = Field(
        default=False,
        description="If true, dropout is intermittent (random)",
    )
    dropout_probability: float = Field(
        default=0.8,
        ge=0.0,
        le=1.0,
        description="Probability of dropout if intermittent",
    )


class DropoutAnomaly(AnomalyInjector):
    """Sensor stops reporting normal values.

    Simulates:
    - Communication failures
    - Sensor disconnection
    - Power loss to sensor
    """

    def __init__(self, config: DropoutAnomalyConfig | None = None) -> None:
        self._dropout_config = config or DropoutAnomalyConfig()
        super().__init__(self._dropout_config)
        self._last_good_value: float | None = None

    @property
    def anomaly_type(self) -> AnomalyType:
        return AnomalyType.DROPOUT

    def reset(self) -> None:
        super().reset()
        self._last_good_value = None

    def _apply_anomaly(self, value: float, timestamp: datetime) -> float:
        # Check intermittent behavior
        if self._dropout_config.intermittent:
            if random.random() > self._dropout_config.dropout_probability:
                self._last_good_value = value
                return value

        # Store last good value
        if self._last_good_value is None:
            self._last_good_value = value

        behavior = self._dropout_config.dropout_behavior
        if behavior == "last_value":
            return self._last_good_value
        elif behavior == "zero":
            return 0.0
        elif behavior == "nan":
            return float("nan")
        else:  # fixed
            return self._dropout_config.fixed_value


class StuckAnomalyConfig(AnomalyConfig):
    """Configuration for stuck anomaly."""

    stuck_value: float | None = Field(
        default=None,
        description="Fixed value to stick at (None = use first value)",
    )


class StuckAnomaly(AnomalyInjector):
    """Sensor stuck at a fixed value.

    Simulates:
    - Mechanical sensor failure
    - ADC failure
    - Frozen software
    """

    def __init__(self, config: StuckAnomalyConfig | None = None) -> None:
        self._stuck_config = config or StuckAnomalyConfig()
        super().__init__(self._stuck_config)
        self._stuck_at: float | None = self._stuck_config.stuck_value

    @property
    def anomaly_type(self) -> AnomalyType:
        return AnomalyType.STUCK

    def reset(self) -> None:
        super().reset()
        self._stuck_at = self._stuck_config.stuck_value

    def _apply_anomaly(self, value: float, timestamp: datetime) -> float:
        if self._stuck_at is None:
            self._stuck_at = value
        return self._stuck_at


class NoiseIncreaseAnomalyConfig(AnomalyConfig):
    """Configuration for noise increase anomaly."""

    noise_multiplier: float = Field(
        default=5.0,
        ge=1.0,
        le=20.0,
        description="Multiplier for noise amplitude",
    )
    noise_std: float = Field(
        default=0.1,
        ge=0.0,
        le=1.0,
        description="Base noise standard deviation as factor of value",
    )


class NoiseIncreaseAnomaly(AnomalyInjector):
    """Increased noise in sensor readings.

    Simulates:
    - Electromagnetic interference
    - Loose connections
    - Degrading sensor
    """

    def __init__(self, config: NoiseIncreaseAnomalyConfig | None = None) -> None:
        self._noise_config = config or NoiseIncreaseAnomalyConfig()
        super().__init__(self._noise_config)

    @property
    def anomaly_type(self) -> AnomalyType:
        return AnomalyType.NOISE_INCREASE

    def _apply_anomaly(self, value: float, timestamp: datetime) -> float:
        noise_std = (
            abs(value)
            * self._noise_config.noise_std
            * self._noise_config.noise_multiplier
            * self._config.magnitude
        )
        noise = random.gauss(0, noise_std)
        return value + noise


class OscillationAnomalyConfig(AnomalyConfig):
    """Configuration for oscillation anomaly."""

    frequency: float = Field(
        default=0.1,
        ge=0.01,
        le=10.0,
        description="Oscillation frequency in Hz",
    )
    amplitude: float = Field(
        default=0.2,
        ge=0.0,
        le=1.0,
        description="Oscillation amplitude as factor of value",
    )


class OscillationAnomaly(AnomalyInjector):
    """Oscillating sensor values.

    Simulates:
    - Control system oscillation
    - Unstable equipment
    - Resonance issues
    """

    def __init__(self, config: OscillationAnomalyConfig | None = None) -> None:
        self._osc_config = config or OscillationAnomalyConfig()
        super().__init__(self._osc_config)

    @property
    def anomaly_type(self) -> AnomalyType:
        return AnomalyType.OSCILLATION

    def _apply_anomaly(self, value: float, timestamp: datetime) -> float:
        if self._activated_at is None:
            return value

        elapsed = (timestamp - self._activated_at).total_seconds()
        phase = 2 * math.pi * self._osc_config.frequency * elapsed
        oscillation = (
            math.sin(phase)
            * self._osc_config.amplitude
            * self._config.magnitude
            * abs(value)
        )
        return value + oscillation


class OffsetAnomalyConfig(AnomalyConfig):
    """Configuration for offset anomaly."""

    offset_value: float = Field(
        default=10.0,
        description="Fixed offset to add to value",
    )
    offset_percent: float | None = Field(
        default=None,
        description="Offset as percentage of value (overrides offset_value)",
    )


class OffsetAnomaly(AnomalyInjector):
    """Fixed offset added to sensor values.

    Simulates:
    - Sensor calibration offset
    - Reference voltage drift
    - Zero-point error
    """

    def __init__(self, config: OffsetAnomalyConfig | None = None) -> None:
        self._offset_config = config or OffsetAnomalyConfig()
        super().__init__(self._offset_config)

    @property
    def anomaly_type(self) -> AnomalyType:
        return AnomalyType.OFFSET

    def _apply_anomaly(self, value: float, timestamp: datetime) -> float:
        if self._offset_config.offset_percent is not None:
            offset = value * (self._offset_config.offset_percent / 100)
        else:
            offset = self._offset_config.offset_value

        return value + (offset * self._config.magnitude)
