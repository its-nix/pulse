"""
YAML-Driven Sensor Simulation
==============================

Lightweight sensor simulation using configuration-driven architecture.

Architecture:
- 3 base classes (BaseSensor, LinearRampSensor, SinusoidalSensor, DiscreteSensor)
- 1 factory function (create_sensor)
- All sensor types defined in config/sensors.yaml

Usage:
    from services.synthetic_generator.generator import create_sensor

    sensor = create_sensor(
        sensor_type="LeakSensor",
        sensor_id="LEAK_01",
        metadata={"floor": 1, "location": "Pump Room"}
    )

    reading = sensor.generate_reading()
    sensor.trigger_anomaly()
    sensor.reset()
"""

import math
import os
import random
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml


class BaseSensor(ABC):
    """Abstract base class for all sensors."""

    def __init__(
        self,
        sensor_id: str,
        system: str,
        unit: str,
        metadata: Optional[Dict[str, Any]] = None
    ):
        self.sensor_id = sensor_id
        self.system = system
        self.unit = unit
        self.metadata = metadata or {}

    @abstractmethod
    def generate_reading(self) -> Dict[str, Any]:
        """Generate a single sensor reading."""
        pass

    @abstractmethod
    def trigger_anomaly(self, anomaly_type: str = "default") -> None:
        """Trigger an anomaly state on the sensor."""
        pass

    @abstractmethod
    def reset(self) -> None:
        """Reset the sensor to normal state."""
        pass

    def _create_payload(self, value: float) -> Dict[str, Any]:
        return {
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "sensorId": self.sensor_id,
            "system": self.system,
            "value": round(value, 4),
            "unit": self.unit,
            "metadata": self.metadata
        }


class LinearRampSensor(BaseSensor):
    """Sensor with linear ramp anomaly behavior."""

    def __init__(
        self,
        sensor_id: str,
        system: str,
        unit: str,
        normal_baseline: float,
        anomaly_target: float,
        noise_std_dev: float = 0.1,
        ramp_up_duration: float = 60.0,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(sensor_id, system, unit, metadata)
        self.normal_baseline = normal_baseline
        self.anomaly_target = anomaly_target
        self.noise_std_dev = noise_std_dev
        self.ramp_up_duration = ramp_up_duration

        self.is_anomalous = False
        self.anomaly_start_time: Optional[float] = None

    def trigger_anomaly(self, anomaly_type: str = "default") -> None:
        if not self.is_anomalous:
            self.is_anomalous = True
            self.anomaly_start_time = time.time()

    def reset(self):
        self.is_anomalous = False
        self.anomaly_start_time = None

    def _get_current_baseline(self) -> float:
        if not self.is_anomalous or self.anomaly_start_time is None:
            return self.normal_baseline

        elapsed = time.time() - self.anomaly_start_time
        if elapsed >= self.ramp_up_duration:
            return self.anomaly_target

        # Linear interpolation
        progress = elapsed / self.ramp_up_duration
        return self.normal_baseline + (self.anomaly_target - self.normal_baseline) * progress

    def generate_reading(self) -> Dict[str, Any]:
        baseline = self._get_current_baseline()
        value = random.gauss(baseline, self.noise_std_dev)
        value = max(0.0, value)  # Ensure non-negative
        return self._create_payload(value)


class SinusoidalSensor(LinearRampSensor):
    """Sensor with sinusoidal pattern overlaid on linear ramp."""

    def __init__(
        self,
        sensor_id: str,
        system: str,
        unit: str,
        normal_baseline: float,
        anomaly_target: float,
        noise_std_dev: float = 0.1,
        ramp_up_duration: float = 60.0,
        period: float = 300.0,
        amplitude: float = 1.0,
        phase_shift: float = 0.0,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system=system,
            unit=unit,
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration,
            metadata=metadata
        )
        self.period = period
        self.amplitude = amplitude
        self.phase_shift = phase_shift

    def _get_current_baseline(self) -> float:
        base = super()._get_current_baseline()
        t = time.time()
        sine_component = self.amplitude * math.sin(2 * math.pi * t / self.period + self.phase_shift)
        return base + sine_component


class DiscreteSensor(BaseSensor):
    """Sensor that emits discrete values (e.g., 0/1, ON/OFF)."""

    def __init__(
        self,
        sensor_id: str,
        system: str,
        unit: str,
        states: List[Any],
        probabilities: List[float],
        anomaly_state: Any,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(sensor_id, system, unit, metadata)
        self.states = states
        self.probabilities = probabilities
        self.anomaly_state = anomaly_state
        self.is_anomalous = False

    def trigger_anomaly(self, anomaly_type: str = "default") -> None:
        self.is_anomalous = True

    def reset(self) -> None:
        self.is_anomalous = False

    def generate_reading(self) -> Dict[str, Any]:
        if self.is_anomalous:
            value = self.anomaly_state
        else:
            value = random.choices(self.states, weights=self.probabilities, k=1)[0]

        return self._create_payload(value)


# =============================================================================
# Factory Function
# =============================================================================

def load_sensor_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    """Load sensor configuration from YAML file."""
    if config_path is None:
        # Default to config/sensors.yaml relative to project root
        project_root = Path(__file__).parent.parent.parent
        config_path = project_root / "config" / "sensors.yaml"

    with open(config_path, 'r') as f:
        return yaml.safe_load(f)


_sensor_config = None


def create_sensor(
    sensor_type: str,
    sensor_id: str,
    metadata: Optional[Dict[str, Any]] = None,
    config_path: Optional[str] = None,
) -> BaseSensor:
    """
    Factory function to create sensors from YAML configuration.

    Args:
        sensor_type: Type of sensor (e.g., "LeakSensor", "TemperatureSensor")
        sensor_id: Unique sensor identifier
        metadata: Optional metadata dict
        config_path: Optional path to YAML config (defaults to config/sensors.yaml)

    Returns:
        Configured sensor instance

    Raises:
        ValueError: If sensor_type not found in config
        ValueError: If pattern is invalid
    """
    global _sensor_config

    # Load config once and cache
    if _sensor_config is None:
        _sensor_config = load_sensor_config(config_path)

    sensor_types = _sensor_config.get("sensor_types", {})

    if sensor_type not in sensor_types:
        raise ValueError(f"Unknown sensor type: {sensor_type}")

    config = sensor_types[sensor_type]
    pattern = config.get("pattern")

    if pattern == "linear":
        return LinearRampSensor(
            sensor_id=sensor_id,
            system=config["system"],
            unit=config["unit"],
            normal_baseline=config["normal_baseline"],
            anomaly_target=config["anomaly_target"],
            noise_std_dev=config.get("noise_std_dev", 0.1),
            ramp_up_duration=config.get("ramp_up_duration", 60.0),
            metadata=metadata
        )

    elif pattern == "sinusoidal":
        return SinusoidalSensor(
            sensor_id=sensor_id,
            system=config["system"],
            unit=config["unit"],
            normal_baseline=config["normal_baseline"],
            anomaly_target=config["anomaly_target"],
            noise_std_dev=config.get("noise_std_dev", 0.1),
            ramp_up_duration=config.get("ramp_up_duration", 60.0),
            period=config.get("period", 300.0),
            amplitude=config.get("amplitude", 1.0),
            phase_shift=config.get("phase_shift", 0.0),
            metadata=metadata
        )

    elif pattern == "discrete":
        return DiscreteSensor(
            sensor_id=sensor_id,
            system=config["system"],
            unit=config["unit"],
            states=config["states"],
            probabilities=config["probabilities"],
            anomaly_state=config["anomaly_state"],
            metadata=metadata
        )

    else:
        raise ValueError(f"Unknown pattern: {pattern}")
