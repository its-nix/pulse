"""Core type definitions and enumerations."""

from enum import Enum
from typing import TypeAlias


class BuildingSystem(str, Enum):
    """11 building systems from Poalim Center requirements."""

    ELECTRICAL = "electrical"
    HVAC = "hvac"
    PLUMBING = "plumbing"
    FIRE_SAFETY = "fire_safety"
    LIGHTING = "lighting"
    SECURITY = "security"
    ELEVATORS = "elevators"
    ENVIRONMENTAL = "environmental"
    SMART_ROOMS = "smart_rooms"
    PARKING = "parking"
    OTHER = "other"


class SensorType(str, Enum):
    """Sensor type enumeration covering all building systems."""

    # Electrical (215 sensors)
    POWER_METER = "power_meter"
    VOLTAGE_SENSOR = "voltage_sensor"
    CURRENT_SENSOR = "current_sensor"
    THD_SENSOR = "thd_sensor"
    FREQUENCY_SENSOR = "frequency_sensor"
    POWER_FACTOR = "power_factor"

    # HVAC (1,100 sensors)
    TEMPERATURE = "temperature"
    HUMIDITY = "humidity"
    CO2 = "co2"
    AIRFLOW = "airflow"
    PRESSURE = "pressure"
    DUCT_PRESSURE = "duct_pressure"
    CHILLER_STATUS = "chiller_status"
    AHU_STATUS = "ahu_status"
    VAV_POSITION = "vav_position"
    FAN_SPEED = "fan_speed"

    # Plumbing (185 sensors)
    WATER_METER = "water_meter"
    LEAK_DETECTOR = "leak_detector"
    WATER_PRESSURE = "water_pressure"
    WATER_TEMPERATURE = "water_temperature"
    TANK_LEVEL = "tank_level"

    # Fire Safety (2,770 sensors)
    SMOKE_DETECTOR = "smoke_detector"
    HEAT_DETECTOR = "heat_detector"
    SPRINKLER_MONITOR = "sprinkler_monitor"
    FIRE_ALARM_STATUS = "fire_alarm_status"
    FIRE_DOOR_STATUS = "fire_door_status"
    EMERGENCY_EXIT = "emergency_exit"

    # Lighting (2,210 sensors)
    OCCUPANCY_SENSOR = "occupancy_sensor"
    DAYLIGHT_SENSOR = "daylight_sensor"
    EMERGENCY_LIGHT = "emergency_light"
    LIGHT_LEVEL = "light_level"
    LIGHT_SWITCH = "light_switch"

    # Security (510 sensors)
    MOTION_DETECTOR = "motion_detector"
    ACCESS_CONTROL = "access_control"
    DOOR_CONTACT = "door_contact"
    GLASS_BREAK = "glass_break"
    CCTV_STATUS = "cctv_status"

    # Elevators (100 sensors)
    ELEVATOR_POSITION = "elevator_position"
    ELEVATOR_DOOR = "elevator_door"
    ELEVATOR_LOAD = "elevator_load"
    ELEVATOR_SPEED = "elevator_speed"
    ELEVATOR_STATUS = "elevator_status"

    # Environmental (570 sensors)
    AIR_QUALITY = "air_quality"
    VOC_SENSOR = "voc_sensor"
    PM25_SENSOR = "pm25_sensor"
    VIBRATION_SENSOR = "vibration_sensor"
    FLOOD_DETECTOR = "flood_detector"
    NOISE_LEVEL = "noise_level"

    # Smart Rooms (500 sensors)
    MULTI_SENSOR = "multi_sensor"
    ROOM_CONTROLLER = "room_controller"

    # Parking (510 sensors)
    PARKING_OCCUPANCY = "parking_occupancy"
    LPR_CAMERA = "lpr_camera"
    PARKING_BARRIER = "parking_barrier"
    PARKING_GUIDANCE = "parking_guidance"

    # Other (718 sensors)
    KITCHEN_SENSOR = "kitchen_sensor"
    WASTE_MONITOR = "waste_monitor"
    IRRIGATION_SENSOR = "irrigation_sensor"
    SOLAR_PANEL = "solar_panel"
    BATTERY_STATUS = "battery_status"
    GENERATOR_STATUS = "generator_status"


class AnomalyType(str, Enum):
    """Types of anomalies that can be injected into sensor readings."""

    SPIKE = "spike"
    DRIFT = "drift"
    DROPOUT = "dropout"
    STUCK = "stuck"
    NOISE_INCREASE = "noise_increase"
    OSCILLATION = "oscillation"
    GRADUAL_DEGRADATION = "gradual_degradation"
    OFFSET = "offset"


class PatternType(str, Enum):
    """Types of temporal patterns for sensor behavior."""

    TIME_OF_DAY = "time_of_day"
    DAY_OF_WEEK = "day_of_week"
    SEASONAL = "seasonal"
    OCCUPANCY_CORRELATED = "occupancy_correlated"
    WEATHER_CORRELATED = "weather_correlated"
    COMPOSITE = "composite"


class SensorStatus(str, Enum):
    """Operational status of a sensor."""

    ACTIVE = "active"
    INACTIVE = "inactive"
    ERROR = "error"
    MAINTENANCE = "maintenance"


class StreamingProtocol(str, Enum):
    """Supported streaming protocols."""

    KAFKA = "kafka"
    MQTT = "mqtt"
    MEMORY = "memory"


# Type aliases for clarity
SensorId: TypeAlias = str
FloorNumber: TypeAlias = int
ZoneId: TypeAlias = str
MetricValue: TypeAlias = float
Timestamp: TypeAlias = str


# Sensor distribution by system (Poalim Center requirements)
SENSOR_COUNTS: dict[BuildingSystem, int] = {
    BuildingSystem.ELECTRICAL: 215,
    BuildingSystem.HVAC: 1100,
    BuildingSystem.PLUMBING: 185,
    BuildingSystem.FIRE_SAFETY: 2770,
    BuildingSystem.LIGHTING: 2210,
    BuildingSystem.SECURITY: 510,
    BuildingSystem.ELEVATORS: 100,
    BuildingSystem.ENVIRONMENTAL: 570,
    BuildingSystem.SMART_ROOMS: 500,
    BuildingSystem.PARKING: 510,
    BuildingSystem.OTHER: 718,
}

TOTAL_SENSORS = sum(SENSOR_COUNTS.values())  # 9,388
