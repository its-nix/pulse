"""Core module containing types, protocols, and exceptions."""

from building_sensors.core.exceptions import (
    BuildingSensorsError,
    ConfigurationError,
    SensorError,
    StreamingError,
)
from building_sensors.core.types import AnomalyType, BuildingSystem, PatternType, SensorType

__all__ = [
    # Types
    "BuildingSystem",
    "SensorType",
    "AnomalyType",
    "PatternType",
    # Exceptions
    "BuildingSensorsError",
    "SensorError",
    "StreamingError",
    "ConfigurationError",
]
