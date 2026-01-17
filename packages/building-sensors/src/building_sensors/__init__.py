"""
building-sensors: Synthetic building sensor data generation.

A reusable Python package for generating realistic synthetic sensor data
for smart building predictive maintenance systems.
"""

from building_sensors.config.presets import PoalimCenterPreset
from building_sensors.core.types import AnomalyType, BuildingSystem, SensorType
from building_sensors.generators.orchestrator import BuildingOrchestrator
from building_sensors.models.readings import SensorReading
from building_sensors.models.topology import BuildingConfig

__version__ = "0.1.0"

__all__ = [
    # Version
    "__version__",
    # Core types
    "BuildingSystem",
    "SensorType",
    "AnomalyType",
    # Models
    "SensorReading",
    "BuildingConfig",
    # Main components
    "BuildingOrchestrator",
    "PoalimCenterPreset",
]
