"""Configuration module for building sensors.

Provides:
- Settings: Pydantic Settings classes for configuration
- TopologyLoader: Load building topology from YAML/JSON
- Presets: Pre-configured building presets (e.g., Poalim Center)
"""

from building_sensors.config.presets import PoalimCenterPreset
from building_sensors.config.settings import (
    KafkaSettings,
    MQTTSettings,
    SensorSettings,
    StreamingSettings,
)
from building_sensors.config.topology_loader import TopologyLoader

__all__ = [
    "SensorSettings",
    "StreamingSettings",
    "KafkaSettings",
    "MQTTSettings",
    "TopologyLoader",
    "PoalimCenterPreset",
]
