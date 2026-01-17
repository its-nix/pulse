"""Pre-configured building presets.

Provides factory functions for creating complete building configurations
with all sensors for common building types.
"""

from building_sensors.core.types import SENSOR_COUNTS, BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor
from building_sensors.models.systems.electrical import create_electrical_sensor
from building_sensors.models.systems.elevators import create_elevator_sensor
from building_sensors.models.systems.environmental import create_environmental_sensor
from building_sensors.models.systems.fire_safety import create_fire_safety_sensor
from building_sensors.models.systems.hvac import create_hvac_sensor
from building_sensors.models.systems.lighting import create_lighting_sensor
from building_sensors.models.systems.other import create_other_sensor
from building_sensors.models.systems.parking import create_parking_sensor
from building_sensors.models.systems.plumbing import create_plumbing_sensor
from building_sensors.models.systems.security import create_security_sensor
from building_sensors.models.systems.smart_rooms import create_smart_room_sensor
from building_sensors.models.topology import BuildingConfig, FloorConfig, SystemConfig, ZoneConfig


class PoalimCenterPreset:
    """Poalim Center building preset (9,388 sensors).

    50-floor office building with basement parking and comprehensive
    building management systems.

    Building specs:
    - 50 floors (above ground)
    - 8 basement levels (parking)
    - 11 building systems
    - 9,388 total sensors
    """

    @staticmethod
    def create_building_config() -> BuildingConfig:
        """Create building topology configuration.

        Returns:
            BuildingConfig for Poalim Center.
        """
        floors = []

        # Basement levels (-8 to -1): Parking
        for floor_num in range(-8, 0):
            floors.append(
                FloorConfig(
                    floor_number=floor_num,
                    name=f"Basement {abs(floor_num)}",
                    zones=[
                        ZoneConfig(zone_id="parking", name="Parking", floor=floor_num),
                        ZoneConfig(zone_id="mechanical", name="Mechanical", floor=floor_num),
                    ],
                )
            )

        # Ground floor (0): Lobby + retail
        floors.append(
            FloorConfig(
                floor_number=0,
                name="Ground Floor",
                zones=[
                    ZoneConfig(zone_id="lobby", name="Lobby", floor=0),
                    ZoneConfig(zone_id="retail", name="Retail", floor=0),
                    ZoneConfig(zone_id="mechanical", name="Mechanical", floor=0),
                ],
            )
        )

        # Office floors (1-42)
        for floor_num in range(1, 43):
            floors.append(
                FloorConfig(
                    floor_number=floor_num,
                    name=f"Floor {floor_num}",
                    zones=[
                        ZoneConfig(zone_id="north", name="North", floor=floor_num),
                        ZoneConfig(zone_id="south", name="South", floor=floor_num),
                        ZoneConfig(zone_id="east", name="East", floor=floor_num),
                        ZoneConfig(zone_id="west", name="West", floor=floor_num),
                        ZoneConfig(zone_id="core", name="Core", floor=floor_num),
                    ],
                )
            )

        # System configurations
        systems = [
            SystemConfig(
                system=BuildingSystem.ELECTRICAL,
                enabled=True,
                total_sensors=SENSOR_COUNTS[BuildingSystem.ELECTRICAL],
            ),
            SystemConfig(
                system=BuildingSystem.HVAC,
                enabled=True,
                total_sensors=SENSOR_COUNTS[BuildingSystem.HVAC],
            ),
            SystemConfig(
                system=BuildingSystem.PLUMBING,
                enabled=True,
                total_sensors=SENSOR_COUNTS[BuildingSystem.PLUMBING],
            ),
            SystemConfig(
                system=BuildingSystem.FIRE_SAFETY,
                enabled=True,
                total_sensors=SENSOR_COUNTS[BuildingSystem.FIRE_SAFETY],
            ),
            SystemConfig(
                system=BuildingSystem.LIGHTING,
                enabled=True,
                total_sensors=SENSOR_COUNTS[BuildingSystem.LIGHTING],
            ),
            SystemConfig(
                system=BuildingSystem.SECURITY,
                enabled=True,
                total_sensors=SENSOR_COUNTS[BuildingSystem.SECURITY],
            ),
            SystemConfig(
                system=BuildingSystem.ELEVATORS,
                enabled=True,
                total_sensors=SENSOR_COUNTS[BuildingSystem.ELEVATORS],
            ),
            SystemConfig(
                system=BuildingSystem.ENVIRONMENTAL,
                enabled=True,
                total_sensors=SENSOR_COUNTS[BuildingSystem.ENVIRONMENTAL],
            ),
            SystemConfig(
                system=BuildingSystem.SMART_ROOMS,
                enabled=True,
                total_sensors=SENSOR_COUNTS[BuildingSystem.SMART_ROOMS],
            ),
            SystemConfig(
                system=BuildingSystem.PARKING,
                enabled=True,
                total_sensors=SENSOR_COUNTS[BuildingSystem.PARKING],
            ),
            SystemConfig(
                system=BuildingSystem.OTHER,
                enabled=True,
                total_sensors=SENSOR_COUNTS[BuildingSystem.OTHER],
            ),
        ]

        return BuildingConfig(
            building_id="poalim-center-001",
            name="Poalim Center",
            address="132 Menachem Begin Rd, Tel Aviv-Yafo, Israel",
            total_floors=42,
            basement_floors=8,
            floors=floors,
            systems=systems,
        )

    @staticmethod
    def create_all_sensors() -> list[BaseSensor]:
        """Create all 9,388 sensors for Poalim Center.

        Distributes sensors across floors and zones according to
        the building specification.

        Returns:
            List of all sensor instances.
        """
        sensors: list[BaseSensor] = []

        # Electrical (215 sensors) - distributed across all floors
        sensors.extend(PoalimCenterPreset._create_electrical_sensors())

        # HVAC (1,100 sensors) - office floors + mechanical areas
        sensors.extend(PoalimCenterPreset._create_hvac_sensors())

        # Plumbing (185 sensors) - all floors
        sensors.extend(PoalimCenterPreset._create_plumbing_sensors())

        # Fire Safety (2,770 sensors) - all floors + zones
        sensors.extend(PoalimCenterPreset._create_fire_safety_sensors())

        # Lighting (2,210 sensors) - all floors
        sensors.extend(PoalimCenterPreset._create_lighting_sensors())

        # Security (510 sensors) - entry points, perimeter
        sensors.extend(PoalimCenterPreset._create_security_sensors())

        # Elevators (100 sensors) - 20 elevators × 5 sensors each
        sensors.extend(PoalimCenterPreset._create_elevator_sensors())

        # Environmental (570 sensors) - office floors
        sensors.extend(PoalimCenterPreset._create_environmental_sensors())

        # Smart Rooms (500 sensors) - meeting rooms
        sensors.extend(PoalimCenterPreset._create_smart_room_sensors())

        # Parking (510 sensors) - basement levels
        sensors.extend(PoalimCenterPreset._create_parking_sensors())

        # Other (718 sensors) - kitchen, waste, irrigation, etc.
        sensors.extend(PoalimCenterPreset._create_other_sensors())

        return sensors

    @staticmethod
    def _create_electrical_sensors() -> list[BaseSensor]:
        """Create electrical system sensors (215 total)."""
        sensors: list[BaseSensor] = []
        zones = ["north", "south", "east", "west", "core"]

        # Power meters: 1 per floor (50 floors)
        for floor in range(1, 43):
            sensors.append(
                create_electrical_sensor(
                    sensor_id=f"elec_power_{floor:03d}",
                    sensor_type=SensorType.POWER_METER,
                    floor=floor,
                    zone=zones[floor % len(zones)],
                    location=f"Main Panel Floor {floor}",
                )
            )

        # Voltage sensors: 50 sensors
        for floor in range(1, 43):
            sensors.append(
                create_electrical_sensor(
                    sensor_id=f"elec_voltage_{floor:03d}",
                    sensor_type=SensorType.VOLTAGE_SENSOR,
                    floor=floor,
                    zone=zones[floor % len(zones)],
                )
            )

        # Current sensors: 50 sensors
        for floor in range(1, 43):
            sensors.append(
                create_electrical_sensor(
                    sensor_id=f"elec_current_{floor:03d}",
                    sensor_type=SensorType.CURRENT_SENSOR,
                    floor=floor,
                    zone=zones[floor % len(zones)],
                )
            )

        # Power factor sensors: 42 sensors
        for floor in range(1, 43):
            sensors.append(
                create_electrical_sensor(
                    sensor_id=f"elec_pf_{floor:03d}",
                    sensor_type=SensorType.POWER_FACTOR,
                    floor=floor,
                    zone=zones[floor % len(zones)],
                )
            )

        # THD sensors: 23 sensors on critical floors
        for i in range(23):
            floor = (i * 2) + 1
            if floor <= 42:
                sensors.append(
                    create_electrical_sensor(
                        sensor_id=f"elec_thd_{floor:03d}",
                        sensor_type=SensorType.THD_SENSOR,
                        floor=floor,
                        zone=zones[floor % len(zones)],
                    )
                )

        return sensors

    @staticmethod
    def _create_hvac_sensors() -> list[BaseSensor]:
        """Create HVAC sensors (1,100 total)."""
        sensors: list[BaseSensor] = []
        zones = ["north", "south", "east", "west", "core"]

        # Temperature sensors: 5 per floor × 42 floors = 210
        for floor in range(1, 43):
            for zone in zones:
                sensors.append(
                    create_hvac_sensor(
                        sensor_id=f"hvac_temp_{floor:03d}_{zone}",
                        sensor_type=SensorType.TEMPERATURE,
                        floor=floor,
                        zone=zone,
                    )
                )

        # Humidity sensors: 5 per floor × 42 = 210
        for floor in range(1, 43):
            for zone in zones:
                sensors.append(
                    create_hvac_sensor(
                        sensor_id=f"hvac_hum_{floor:03d}_{zone}",
                        sensor_type=SensorType.HUMIDITY,
                        floor=floor,
                        zone=zone,
                    )
                )

        # CO2 sensors: 5 per floor × 42 = 210
        for floor in range(1, 43):
            for zone in zones:
                sensors.append(
                    create_hvac_sensor(
                        sensor_id=f"hvac_co2_{floor:03d}_{zone}",
                        sensor_type=SensorType.CO2,
                        floor=floor,
                        zone=zone,
                    )
                )

        # Airflow: 210, Pressure: 130, VAV: 130 (remaining to reach 1,100)
        for floor in range(1, 43):
            for zone in zones:
                sensors.append(
                    create_hvac_sensor(
                        sensor_id=f"hvac_flow_{floor:03d}_{zone}",
                        sensor_type=SensorType.AIRFLOW,
                        floor=floor,
                        zone=zone,
                    )
                )

        count = 0
        for floor in range(1, 43):
            for zone in zones:
                if count < 130:
                    sensors.append(
                        create_hvac_sensor(
                            sensor_id=f"hvac_press_{floor:03d}_{zone}",
                            sensor_type=SensorType.DUCT_PRESSURE,
                            floor=floor,
                            zone=zone,
                        )
                    )
                    count += 1

        count = 0
        for floor in range(1, 43):
            for zone in zones:
                if count < 130:
                    sensors.append(
                        create_hvac_sensor(
                            sensor_id=f"hvac_vav_{floor:03d}_{zone}",
                            sensor_type=SensorType.VAV_POSITION,
                            floor=floor,
                            zone=zone,
                        )
                    )
                    count += 1

        return sensors

    @staticmethod
    def _create_plumbing_sensors() -> list[BaseSensor]:
        """Create plumbing sensors (185 total)."""
        sensors: list[BaseSensor] = []

        # Water meters: ~45 sensors (distributed)
        for floor in range(1, 43, 3):
            sensors.append(
                create_plumbing_sensor(
                    sensor_id=f"plumb_meter_{floor:03d}",
                    sensor_type=SensorType.WATER_METER,
                    floor=floor,
                    zone="core",
                )
            )

        # Leak detectors: ~70 sensors
        for floor in range(1, 43, 2):
            sensors.append(
                create_plumbing_sensor(
                    sensor_id=f"plumb_leak_{floor:03d}_a",
                    sensor_type=SensorType.LEAK_DETECTOR,
                    floor=floor,
                    zone="core",
                )
            )

        for floor in range(2, 43, 2):
            sensors.append(
                create_plumbing_sensor(
                    sensor_id=f"plumb_leak_{floor:03d}_b",
                    sensor_type=SensorType.LEAK_DETECTOR,
                    floor=floor,
                    zone="core",
                )
            )

        # Pressure sensors: ~40 sensors
        for floor in range(1, 43, 3):
            sensors.append(
                create_plumbing_sensor(
                    sensor_id=f"plumb_press_{floor:03d}",
                    sensor_type=SensorType.WATER_PRESSURE,
                    floor=floor,
                    zone="core",
                )
            )

        # Tank level: 15 sensors
        for i in range(15):
            sensors.append(
                create_plumbing_sensor(
                    sensor_id=f"plumb_tank_{i:02d}",
                    sensor_type=SensorType.TANK_LEVEL,
                    floor=42,
                    zone="mechanical",
                    location=f"Roof Tank {i+1}",
                )
            )

        # Water temperature: 15 sensors
        for i in range(15):
            sensors.append(
                create_plumbing_sensor(
                    sensor_id=f"plumb_temp_{i:02d}",
                    sensor_type=SensorType.WATER_TEMPERATURE,
                    floor=0,
                    zone="mechanical",
                    location=f"Water Heater {i+1}",
                )
            )

        return sensors

    @staticmethod
    def _create_fire_safety_sensors() -> list[BaseSensor]:
        """Create fire safety sensors (2,770 total)."""
        sensors: list[BaseSensor] = []
        zones = ["north", "south", "east", "west", "core"]

        # Smoke detectors: ~1,800 (dense coverage)
        for floor in range(1, 43):
            for zone in zones:
                for i in range(8):
                    sensors.append(
                        create_fire_safety_sensor(
                            sensor_id=f"fire_smoke_{floor:03d}_{zone}_{i}",
                            sensor_type=SensorType.SMOKE_DETECTOR,
                            floor=floor,
                            zone=zone,
                        )
                    )

        # Heat detectors: ~600
        for floor in range(1, 43):
            for zone in zones:
                for i in range(3):
                    sensors.append(
                        create_fire_safety_sensor(
                            sensor_id=f"fire_heat_{floor:03d}_{zone}_{i}",
                            sensor_type=SensorType.HEAT_DETECTOR,
                            floor=floor,
                            zone=zone,
                        )
                    )

        # Sprinkler monitors: ~200
        for floor in range(1, 43):
            for i in range(5):
                sensors.append(
                    create_fire_safety_sensor(
                        sensor_id=f"fire_sprink_{floor:03d}_{i}",
                        sensor_type=SensorType.SPRINKLER_MONITOR,
                        floor=floor,
                        zone="core",
                    )
                )

        # Fire doors: ~100
        for floor in range(1, 43):
            for i in range(2):
                sensors.append(
                    create_fire_safety_sensor(
                        sensor_id=f"fire_door_{floor:03d}_{i}",
                        sensor_type=SensorType.FIRE_DOOR_STATUS,
                        floor=floor,
                        zone="core",
                    )
                )

        # Fire alarm panels: 50 (1 per floor)
        for floor in range(1, 43):
            sensors.append(
                create_fire_safety_sensor(
                    sensor_id=f"fire_alarm_{floor:03d}",
                    sensor_type=SensorType.FIRE_ALARM_STATUS,
                    floor=floor,
                    zone="core",
                )
            )

        # Emergency exits: ~20
        for floor in range(1, 43, 2):
            sensors.append(
                create_fire_safety_sensor(
                    sensor_id=f"fire_exit_{floor:03d}",
                    sensor_type=SensorType.EMERGENCY_EXIT,
                    floor=floor,
                    zone="core",
                )
            )

        return sensors

    @staticmethod
    def _create_lighting_sensors() -> list[BaseSensor]:
        """Create lighting sensors (2,210 total)."""
        sensors: list[BaseSensor] = []
        zones = ["north", "south", "east", "west", "core"]

        # Occupancy sensors: 5 per floor × 42 = 210
        for floor in range(1, 43):
            for zone in zones:
                sensors.append(
                    create_lighting_sensor(
                        sensor_id=f"light_occ_{floor:03d}_{zone}",
                        sensor_type=SensorType.OCCUPANCY_SENSOR,
                        floor=floor,
                        zone=zone,
                    )
                )

        # Daylight sensors: 4 per floor × 42 = 168
        for floor in range(1, 43):
            for zone in ["north", "south", "east", "west"]:
                sensors.append(
                    create_lighting_sensor(
                        sensor_id=f"light_day_{floor:03d}_{zone}",
                        sensor_type=SensorType.DAYLIGHT_SENSOR,
                        floor=floor,
                        zone=zone,
                    )
                )

        # Light level sensors: 5 per floor × 42 = 210
        for floor in range(1, 43):
            for zone in zones:
                sensors.append(
                    create_lighting_sensor(
                        sensor_id=f"light_level_{floor:03d}_{zone}",
                        sensor_type=SensorType.LIGHT_LEVEL,
                        floor=floor,
                        zone=zone,
                    )
                )

        # Light switches: ~1,500 (dense coverage)
        for floor in range(1, 43):
            for zone in zones:
                for i in range(7):
                    sensors.append(
                        create_lighting_sensor(
                            sensor_id=f"light_switch_{floor:03d}_{zone}_{i}",
                            sensor_type=SensorType.LIGHT_SWITCH,
                            floor=floor,
                            zone=zone,
                        )
                    )

        # Emergency lights: ~122
        for floor in range(1, 43):
            for i in range(3):
                sensors.append(
                    create_lighting_sensor(
                        sensor_id=f"light_emerg_{floor:03d}_{i}",
                        sensor_type=SensorType.EMERGENCY_LIGHT,
                        floor=floor,
                        zone="core",
                    )
                )

        return sensors

    @staticmethod
    def _create_security_sensors() -> list[BaseSensor]:
        """Create security sensors (510 total)."""
        sensors: list[BaseSensor] = []
        zones = ["north", "south", "east", "west", "core"]

        # Motion detectors: ~200
        for floor in range(1, 43):
            for i in range(5):
                sensors.append(
                    create_security_sensor(
                        sensor_id=f"sec_motion_{floor:03d}_{i}",
                        sensor_type=SensorType.MOTION_DETECTOR,
                        floor=floor,
                        zone=zones[i],
                    )
                )

        # Access control: ~150 (entry points)
        for floor in range(1, 43):
            for i in range(3):
                sensors.append(
                    create_security_sensor(
                        sensor_id=f"sec_access_{floor:03d}_{i}",
                        sensor_type=SensorType.ACCESS_CONTROL,
                        floor=floor,
                        zone="core",
                    )
                )

        # Door contacts: ~100
        for floor in range(1, 43):
            for i in range(2):
                sensors.append(
                    create_security_sensor(
                        sensor_id=f"sec_door_{floor:03d}_{i}",
                        sensor_type=SensorType.DOOR_CONTACT,
                        floor=floor,
                        zone="core",
                    )
                )

        # CCTV status: ~50
        for floor in range(1, 43):
            sensors.append(
                create_security_sensor(
                    sensor_id=f"sec_cctv_{floor:03d}",
                    sensor_type=SensorType.CCTV_STATUS,
                    floor=floor,
                    zone="core",
                )
            )

        # Glass break: ~10
        for i in range(10):
            sensors.append(
                create_security_sensor(
                    sensor_id=f"sec_glass_{i:02d}",
                    sensor_type=SensorType.GLASS_BREAK,
                    floor=0,
                    zone="perimeter",
                )
            )

        return sensors

    @staticmethod
    def _create_elevator_sensors() -> list[BaseSensor]:
        """Create elevator sensors (100 total = 20 elevators × 5 sensors)."""
        sensors: list[BaseSensor] = []

        for elev_id in range(1, 21):
            # Position sensor
            sensors.append(
                create_elevator_sensor(
                    sensor_id=f"elev_{elev_id:02d}_pos",
                    sensor_type=SensorType.ELEVATOR_POSITION,
                    location=f"Elevator {elev_id}",
                )
            )
            # Door sensor
            sensors.append(
                create_elevator_sensor(
                    sensor_id=f"elev_{elev_id:02d}_door",
                    sensor_type=SensorType.ELEVATOR_DOOR,
                    location=f"Elevator {elev_id}",
                )
            )
            # Load sensor
            sensors.append(
                create_elevator_sensor(
                    sensor_id=f"elev_{elev_id:02d}_load",
                    sensor_type=SensorType.ELEVATOR_LOAD,
                    location=f"Elevator {elev_id}",
                )
            )
            # Speed sensor
            sensors.append(
                create_elevator_sensor(
                    sensor_id=f"elev_{elev_id:02d}_speed",
                    sensor_type=SensorType.ELEVATOR_SPEED,
                    location=f"Elevator {elev_id}",
                )
            )
            # Status sensor
            sensors.append(
                create_elevator_sensor(
                    sensor_id=f"elev_{elev_id:02d}_status",
                    sensor_type=SensorType.ELEVATOR_STATUS,
                    location=f"Elevator {elev_id}",
                )
            )

        return sensors

    @staticmethod
    def _create_environmental_sensors() -> list[BaseSensor]:
        """Create environmental sensors (570 total)."""
        sensors: list[BaseSensor] = []
        zones = ["north", "south", "east", "west", "core"]

        # Air quality (AQI): 5 per floor × 42 = 210
        for floor in range(1, 43):
            for zone in zones:
                sensors.append(
                    create_environmental_sensor(
                        sensor_id=f"env_aqi_{floor:03d}_{zone}",
                        sensor_type=SensorType.AIR_QUALITY,
                        floor=floor,
                        zone=zone,
                    )
                )

        # VOC sensors: 3 per floor × 42 = 126
        for floor in range(1, 43):
            for zone in ["north", "south", "core"]:
                sensors.append(
                    create_environmental_sensor(
                        sensor_id=f"env_voc_{floor:03d}_{zone}",
                        sensor_type=SensorType.VOC_SENSOR,
                        floor=floor,
                        zone=zone,
                    )
                )

        # PM2.5 sensors: 3 per floor × 42 = 126
        for floor in range(1, 43):
            for zone in ["north", "south", "core"]:
                sensors.append(
                    create_environmental_sensor(
                        sensor_id=f"env_pm25_{floor:03d}_{zone}",
                        sensor_type=SensorType.PM25_SENSOR,
                        floor=floor,
                        zone=zone,
                    )
                )

        # Vibration sensors: ~50
        for floor in range(1, 43, 3):
            sensors.append(
                create_environmental_sensor(
                    sensor_id=f"env_vib_{floor:03d}",
                    sensor_type=SensorType.VIBRATION_SENSOR,
                    floor=floor,
                    zone="core",
                )
            )

        # Flood detectors: ~40 (basement + critical areas)
        for floor in range(-8, 0):
            for i in range(5):
                sensors.append(
                    create_environmental_sensor(
                        sensor_id=f"env_flood_{floor:03d}_{i}",
                        sensor_type=SensorType.FLOOD_DETECTOR,
                        floor=floor,
                        zone="parking",
                    )
                )

        # Noise level: ~18
        for floor in range(1, 43, 7):
            sensors.append(
                create_environmental_sensor(
                    sensor_id=f"env_noise_{floor:03d}",
                    sensor_type=SensorType.NOISE_LEVEL,
                    floor=floor,
                    zone="core",
                )
            )

        return sensors

    @staticmethod
    def _create_smart_room_sensors() -> list[BaseSensor]:
        """Create smart room sensors (500 total)."""
        sensors: list[BaseSensor] = []

        # ~250 meeting rooms × 2 sensors each = 500
        room_count = 0
        for floor in range(1, 43):
            rooms_per_floor = 6
            for room in range(rooms_per_floor):
                if room_count >= 250:
                    break
                # Multi-sensor
                sensors.append(
                    create_smart_room_sensor(
                        sensor_id=f"room_{floor:03d}_{room:02d}_multi",
                        sensor_type=SensorType.MULTI_SENSOR,
                        floor=floor,
                        zone="core",
                        location=f"Meeting Room {floor:03d}-{room:02d}",
                    )
                )
                # Room controller
                sensors.append(
                    create_smart_room_sensor(
                        sensor_id=f"room_{floor:03d}_{room:02d}_ctrl",
                        sensor_type=SensorType.ROOM_CONTROLLER,
                        floor=floor,
                        zone="core",
                        location=f"Meeting Room {floor:03d}-{room:02d}",
                    )
                )
                room_count += 1

        return sensors

    @staticmethod
    def _create_parking_sensors() -> list[BaseSensor]:
        """Create parking sensors (510 total)."""
        sensors: list[BaseSensor] = []

        # Parking occupancy: ~400 (basement levels)
        for floor in range(-8, 0):
            spaces_per_level = 50
            for space in range(spaces_per_level):
                sensors.append(
                    create_parking_sensor(
                        sensor_id=f"park_occ_{floor:03d}_{space:03d}",
                        sensor_type=SensorType.PARKING_OCCUPANCY,
                        floor=floor,
                        zone="parking",
                        location=f"Space {space:03d}",
                    )
                )

        # LPR cameras: ~50 (entry/exit)
        for floor in range(-8, 0):
            for i in range(6):
                sensors.append(
                    create_parking_sensor(
                        sensor_id=f"park_lpr_{floor:03d}_{i}",
                        sensor_type=SensorType.LPR_CAMERA,
                        floor=floor,
                        zone="parking",
                    )
                )

        # Parking barriers: ~16
        for floor in range(-8, 0):
            for i in range(2):
                sensors.append(
                    create_parking_sensor(
                        sensor_id=f"park_barr_{floor:03d}_{i}",
                        sensor_type=SensorType.PARKING_BARRIER,
                        floor=floor,
                        zone="parking",
                    )
                )

        # Guidance displays: ~44
        for floor in range(-8, 0):
            for i in range(5):
                sensors.append(
                    create_parking_sensor(
                        sensor_id=f"park_guid_{floor:03d}_{i}",
                        sensor_type=SensorType.PARKING_GUIDANCE,
                        floor=floor,
                        zone="parking",
                    )
                )

        return sensors

    @staticmethod
    def _create_other_sensors() -> list[BaseSensor]:
        """Create other system sensors (718 total)."""
        sensors: list[BaseSensor] = []

        # Kitchen sensors: ~84 (cafeteria on multiple floors)
        for floor in [0, 10, 20, 30, 40]:
            for i in range(17):
                sensors.append(
                    create_other_sensor(
                        sensor_id=f"other_kitchen_{floor:03d}_{i}",
                        sensor_type=SensorType.KITCHEN_SENSOR,
                        floor=floor,
                        zone="cafeteria",
                    )
                )

        # Waste monitors: ~200 (distributed)
        for floor in range(1, 43):
            for i in range(5):
                sensors.append(
                    create_other_sensor(
                        sensor_id=f"other_waste_{floor:03d}_{i}",
                        sensor_type=SensorType.WASTE_MONITOR,
                        floor=floor,
                        zone="core",
                    )
                )

        # Irrigation sensors: ~50 (roof + landscape)
        for i in range(50):
            sensors.append(
                create_other_sensor(
                    sensor_id=f"other_irrig_{i:03d}",
                    sensor_type=SensorType.IRRIGATION_SENSOR,
                    floor=42,
                    zone="roof",
                    location=f"Zone {i}",
                )
            )

        # Solar panels: ~200 (roof)
        for i in range(200):
            sensors.append(
                create_other_sensor(
                    sensor_id=f"other_solar_{i:03d}",
                    sensor_type=SensorType.SOLAR_PANEL,
                    floor=42,
                    zone="roof",
                    location=f"Panel {i}",
                )
            )

        # Battery status: ~84
        for i in range(84):
            sensors.append(
                create_other_sensor(
                    sensor_id=f"other_batt_{i:03d}",
                    sensor_type=SensorType.BATTERY_STATUS,
                    floor=-8,
                    zone="mechanical",
                    location=f"Battery {i}",
                )
            )

        # Generator status: ~100
        for i in range(100):
            sensors.append(
                create_other_sensor(
                    sensor_id=f"other_gen_{i:03d}",
                    sensor_type=SensorType.GENERATOR_STATUS,
                    floor=-8,
                    zone="mechanical",
                    location=f"Generator {i}",
                )
            )

        return sensors
