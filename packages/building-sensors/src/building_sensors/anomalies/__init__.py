"""Anomaly injection system for testing and demos."""

from building_sensors.anomalies.base import AnomalyConfig, AnomalyInjector
from building_sensors.anomalies.scenarios import AnomalyScenario, get_scenario, list_scenarios
from building_sensors.anomalies.types import (
    DriftAnomaly,
    DriftAnomalyConfig,
    DropoutAnomaly,
    DropoutAnomalyConfig,
    NoiseIncreaseAnomaly,
    NoiseIncreaseAnomalyConfig,
    OffsetAnomaly,
    OffsetAnomalyConfig,
    OscillationAnomaly,
    OscillationAnomalyConfig,
    SpikeAnomaly,
    SpikeAnomalyConfig,
    StuckAnomaly,
    StuckAnomalyConfig,
)

__all__ = [
    # Base
    "AnomalyInjector",
    "AnomalyConfig",
    # Types
    "SpikeAnomaly",
    "SpikeAnomalyConfig",
    "DriftAnomaly",
    "DriftAnomalyConfig",
    "DropoutAnomaly",
    "DropoutAnomalyConfig",
    "StuckAnomaly",
    "StuckAnomalyConfig",
    "NoiseIncreaseAnomaly",
    "NoiseIncreaseAnomalyConfig",
    "OscillationAnomaly",
    "OscillationAnomalyConfig",
    "OffsetAnomaly",
    "OffsetAnomalyConfig",
    # Scenarios
    "AnomalyScenario",
    "list_scenarios",
    "get_scenario",
]
