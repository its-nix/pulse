"""Building system sensor implementations.

Each module provides sensor classes for a specific building system,
implementing realistic value generation for that domain.
"""

from building_sensors.models.systems.electrical import (
    CurrentSensor,
    PowerFactorSensor,
    PowerMeterSensor,
    THDSensor,
    VoltageSensor,
)
from building_sensors.models.systems.elevators import (
    ElevatorDoorSensor,
    ElevatorLoadSensor,
    ElevatorPositionSensor,
    ElevatorSpeedSensor,
)
from building_sensors.models.systems.environmental import (
    AirQualitySensor,
    FloodDetector,
    NoiseLevelSensor,
    PM25Sensor,
    VibrationSensor,
    VOCSensor,
)
from building_sensors.models.systems.fire_safety import (
    FireDoorSensor,
    HeatDetector,
    SmokeDetector,
    SprinklerMonitor,
)
from building_sensors.models.systems.hvac import (
    AirflowSensor,
    CO2Sensor,
    DuctPressureSensor,
    HumiditySensor,
    TemperatureSensor,
)
from building_sensors.models.systems.lighting import (
    DaylightSensor,
    EmergencyLightSensor,
    LightLevelSensor,
    OccupancySensor,
)
from building_sensors.models.systems.other import (
    IrrigationSensor,
    KitchenSensor,
    WasteMonitor,
)
from building_sensors.models.systems.parking import (
    LPRCamera,
    ParkingBarrierSensor,
    ParkingOccupancySensor,
)
from building_sensors.models.systems.plumbing import (
    LeakDetector,
    TankLevelSensor,
    WaterMeter,
    WaterPressureSensor,
)
from building_sensors.models.systems.security import (
    AccessControlSensor,
    DoorContactSensor,
    MotionDetector,
)
from building_sensors.models.systems.smart_rooms import MultiSensor, RoomControllerSensor

__all__ = [
    # Electrical
    "PowerMeterSensor",
    "VoltageSensor",
    "CurrentSensor",
    "THDSensor",
    "PowerFactorSensor",
    # HVAC
    "TemperatureSensor",
    "HumiditySensor",
    "CO2Sensor",
    "AirflowSensor",
    "DuctPressureSensor",
    # Plumbing
    "WaterMeter",
    "LeakDetector",
    "WaterPressureSensor",
    "TankLevelSensor",
    # Fire Safety
    "SmokeDetector",
    "HeatDetector",
    "SprinklerMonitor",
    "FireDoorSensor",
    # Lighting
    "OccupancySensor",
    "DaylightSensor",
    "EmergencyLightSensor",
    "LightLevelSensor",
    # Security
    "MotionDetector",
    "AccessControlSensor",
    "DoorContactSensor",
    # Elevators
    "ElevatorPositionSensor",
    "ElevatorDoorSensor",
    "ElevatorLoadSensor",
    "ElevatorSpeedSensor",
    # Environmental
    "AirQualitySensor",
    "VOCSensor",
    "PM25Sensor",
    "VibrationSensor",
    "FloodDetector",
    "NoiseLevelSensor",
    # Smart Rooms
    "MultiSensor",
    "RoomControllerSensor",
    # Parking
    "ParkingOccupancySensor",
    "LPRCamera",
    "ParkingBarrierSensor",
    # Other
    "KitchenSensor",
    "WasteMonitor",
    "IrrigationSensor",
]
