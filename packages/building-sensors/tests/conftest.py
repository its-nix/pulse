"""Shared pytest fixtures for building-sensors tests."""

from datetime import datetime

import pytest
from httpx import AsyncClient

from building_sensors.config.presets import PoalimCenterPreset
from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.generators.orchestrator import BuildingOrchestrator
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
from building_sensors.streaming.memory import InMemoryAdapter


@pytest.fixture
def sample_building_config() -> BuildingConfig:
    """Minimal building config for testing."""
    return BuildingConfig(
        building_id="test-building-001",
        name="Test Building",
        address="123 Test St",
        total_floors=2,
        basement_floors=0,
        floors=[
            FloorConfig(
                floor_number=1,
                name="Floor 1",
                zones=[
                    ZoneConfig(zone_id="north", name="North Zone", floor=1),
                    ZoneConfig(zone_id="south", name="South Zone", floor=1),
                ],
            ),
            FloorConfig(
                floor_number=2,
                name="Floor 2",
                zones=[
                    ZoneConfig(zone_id="east", name="East Zone", floor=2),
                    ZoneConfig(zone_id="west", name="West Zone", floor=2),
                ],
            ),
        ],
        systems=[
            SystemConfig(
                system=BuildingSystem.HVAC,
                total_sensors=10,
            ),
            SystemConfig(
                system=BuildingSystem.ELECTRICAL,
                total_sensors=5,
            ),
        ],
    )


@pytest.fixture
def test_sensors() -> list[BaseSensor]:
    """Small set of test sensors (one per system)."""
    sensors = [
        # Electrical
        create_electrical_sensor(
            sensor_id="test_elec_001",
            sensor_type=SensorType.POWER_METER,
            floor=1,
            zone="north",
        ),
        # HVAC
        create_hvac_sensor(
            sensor_id="test_hvac_001",
            sensor_type=SensorType.TEMPERATURE,
            floor=1,
            zone="north",
        ),
        # Plumbing
        create_plumbing_sensor(
            sensor_id="test_plumb_001",
            sensor_type=SensorType.WATER_METER,
            floor=1,
            zone="core",
        ),
        # Fire Safety
        create_fire_safety_sensor(
            sensor_id="test_fire_001",
            sensor_type=SensorType.SMOKE_DETECTOR,
            floor=1,
            zone="north",
        ),
        # Lighting
        create_lighting_sensor(
            sensor_id="test_light_001",
            sensor_type=SensorType.OCCUPANCY_SENSOR,
            floor=1,
            zone="north",
        ),
        # Security
        create_security_sensor(
            sensor_id="test_sec_001",
            sensor_type=SensorType.MOTION_DETECTOR,
            floor=1,
            zone="north",
        ),
        # Elevators
        create_elevator_sensor(
            sensor_id="test_elev_001",
            sensor_type=SensorType.ELEVATOR_POSITION,
            location="Elevator 1",
        ),
        # Environmental
        create_environmental_sensor(
            sensor_id="test_env_001",
            sensor_type=SensorType.AIR_QUALITY,
            floor=1,
            zone="north",
        ),
        # Smart Rooms
        create_smart_room_sensor(
            sensor_id="test_room_001",
            sensor_type=SensorType.MULTI_SENSOR,
            floor=1,
            zone="north",
        ),
        # Parking
        create_parking_sensor(
            sensor_id="test_park_001",
            sensor_type=SensorType.PARKING_OCCUPANCY,
            floor=-1,
            zone="parking",
        ),
        # Other
        create_other_sensor(
            sensor_id="test_other_001",
            sensor_type=SensorType.SOLAR_PANEL,
            floor=10,
            zone="roof",
        ),
    ]
    return sensors


@pytest.fixture
def orchestrator(test_sensors: list[BaseSensor], sample_building_config: BuildingConfig) -> BuildingOrchestrator:
    """Orchestrator with test sensors."""
    return BuildingOrchestrator(
        building_config=sample_building_config,
        sensors=test_sensors,
    )


@pytest.fixture
def in_memory_adapter() -> InMemoryAdapter:
    """In-memory adapter for testing."""
    return InMemoryAdapter(max_readings=1000)


@pytest.fixture
async def test_client(orchestrator: BuildingOrchestrator) -> AsyncClient:
    """FastAPI test client."""
    from building_sensors.api import create_app

    app = create_app(orchestrator)

    async with AsyncClient(app=app, base_url="http://test") as client:
        yield client


@pytest.fixture
def fixed_timestamp() -> datetime:
    """Fixed timestamp for deterministic tests."""
    return datetime(2024, 6, 15, 14, 30, 0)  # Saturday, June 15, 2024 at 2:30 PM


@pytest.fixture
def poalim_center_config() -> BuildingConfig:
    """Poalim Center building configuration."""
    return PoalimCenterPreset.create_building_config()


@pytest.fixture
def small_sensor_set() -> list[BaseSensor]:
    """Small subset of sensors for performance tests (100 sensors)."""
    sensors = []

    # Create 10 sensors per system
    for i in range(10):
        sensors.append(
            create_hvac_sensor(
                sensor_id=f"perf_hvac_{i:03d}",
                sensor_type=SensorType.TEMPERATURE,
                floor=i % 5 + 1,
                zone=["north", "south", "east", "west"][i % 4],
            )
        )
        sensors.append(
            create_electrical_sensor(
                sensor_id=f"perf_elec_{i:03d}",
                sensor_type=SensorType.POWER_METER,
                floor=i % 5 + 1,
                zone=["north", "south"][i % 2],
            )
        )
        sensors.append(
            create_lighting_sensor(
                sensor_id=f"perf_light_{i:03d}",
                sensor_type=SensorType.OCCUPANCY_SENSOR,
                floor=i % 5 + 1,
                zone=["north", "south", "east", "west"][i % 4],
            )
        )
        sensors.append(
            create_fire_safety_sensor(
                sensor_id=f"perf_fire_{i:03d}",
                sensor_type=SensorType.SMOKE_DETECTOR,
                floor=i % 5 + 1,
                zone=["north", "south"][i % 2],
            )
        )
        sensors.append(
            create_plumbing_sensor(
                sensor_id=f"perf_plumb_{i:03d}",
                sensor_type=SensorType.WATER_METER,
                floor=i % 5 + 1,
                zone="core",
            )
        )
        sensors.append(
            create_security_sensor(
                sensor_id=f"perf_sec_{i:03d}",
                sensor_type=SensorType.MOTION_DETECTOR,
                floor=i % 5 + 1,
                zone=["north", "south"][i % 2],
            )
        )
        sensors.append(
            create_environmental_sensor(
                sensor_id=f"perf_env_{i:03d}",
                sensor_type=SensorType.AIR_QUALITY,
                floor=i % 5 + 1,
                zone=["north", "south", "east", "west"][i % 4],
            )
        )
        sensors.append(
            create_parking_sensor(
                sensor_id=f"perf_park_{i:03d}",
                sensor_type=SensorType.PARKING_OCCUPANCY,
                floor=-1,
                zone="parking",
            )
        )
        sensors.append(
            create_smart_room_sensor(
                sensor_id=f"perf_room_{i:03d}",
                sensor_type=SensorType.MULTI_SENSOR,
                floor=i % 5 + 1,
                zone="core",
            )
        )
        sensors.append(
            create_other_sensor(
                sensor_id=f"perf_other_{i:03d}",
                sensor_type=SensorType.WASTE_MONITOR,
                floor=i % 5 + 1,
                zone="core",
            )
        )

    return sensors
