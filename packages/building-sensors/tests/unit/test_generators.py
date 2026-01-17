"""Unit tests for generators and orchestrator."""

from datetime import datetime

import pytest

from building_sensors.core.types import BuildingSystem
from building_sensors.generators.batch_generator import BatchGenerator
from building_sensors.generators.orchestrator import BuildingOrchestrator
from building_sensors.generators.sensor_generator import SensorGenerator
from building_sensors.models.base import BaseSensor
from building_sensors.models.topology import BuildingConfig
from building_sensors.streaming.memory import InMemoryAdapter


class TestSensorGenerator:
    """Test SensorGenerator for single sensor."""

    def test_sensor_generator_creation(self, test_sensors: list[BaseSensor]):
        """Test creating a sensor generator."""
        sensor = test_sensors[0]
        generator = SensorGenerator(sensor)

        assert generator.get_sensor_count() == 1
        assert generator.get_sensor() == sensor

    def test_sensor_generator_generate(
        self, test_sensors: list[BaseSensor], fixed_timestamp: datetime
    ):
        """Test generating a reading."""
        sensor = test_sensors[0]
        generator = SensorGenerator(sensor)

        readings = generator.generate(fixed_timestamp)

        assert len(readings) == 1
        assert readings[0].sensor_id == sensor.config.sensor_id
        assert readings[0].timestamp == fixed_timestamp

    def test_sensor_generator_metadata(self, test_sensors: list[BaseSensor]):
        """Test getting generator metadata."""
        sensor = test_sensors[0]
        generator = SensorGenerator(sensor)

        metadata = generator.get_metadata()

        assert metadata["generator_type"] == "single"
        assert metadata["sensor_id"] == sensor.config.sensor_id
        assert "system" in metadata
        assert "is_active" in metadata


class TestBatchGenerator:
    """Test BatchGenerator for multiple sensors."""

    def test_batch_generator_creation(self, test_sensors: list[BaseSensor]):
        """Test creating a batch generator."""
        generator = BatchGenerator(test_sensors)

        assert generator.get_sensor_count() == len(test_sensors)

    def test_batch_generator_generate(
        self, test_sensors: list[BaseSensor], fixed_timestamp: datetime
    ):
        """Test generating batch readings."""
        generator = BatchGenerator(test_sensors)

        readings = generator.generate(fixed_timestamp)

        assert len(readings) == len(test_sensors)
        for reading in readings:
            assert reading.timestamp == fixed_timestamp

    def test_batch_generator_by_system(
        self, test_sensors: list[BaseSensor], fixed_timestamp: datetime
    ):
        """Test generating readings by system."""
        generator = BatchGenerator(test_sensors)

        hvac_readings = generator.generate_by_system(BuildingSystem.HVAC, fixed_timestamp)

        assert len(hvac_readings) >= 1
        for reading in hvac_readings:
            assert reading.system == BuildingSystem.HVAC

    def test_batch_generator_by_floor(
        self, test_sensors: list[BaseSensor], fixed_timestamp: datetime
    ):
        """Test generating readings by floor."""
        generator = BatchGenerator(test_sensors)

        floor_1_readings = generator.generate_by_floor(1, fixed_timestamp)

        assert len(floor_1_readings) >= 1
        for reading in floor_1_readings:
            assert reading.floor == 1

    def test_batch_generator_add_sensor(self, test_sensors: list[BaseSensor]):
        """Test adding a sensor at runtime."""
        generator = BatchGenerator(test_sensors[:5])
        initial_count = generator.get_sensor_count()

        generator.add_sensor(test_sensors[5])

        assert generator.get_sensor_count() == initial_count + 1

    def test_batch_generator_remove_sensor(self, test_sensors: list[BaseSensor]):
        """Test removing a sensor."""
        generator = BatchGenerator(test_sensors)
        initial_count = generator.get_sensor_count()

        removed = generator.remove_sensor(test_sensors[0].config.sensor_id)

        assert removed is True
        assert generator.get_sensor_count() == initial_count - 1

    def test_batch_generator_get_sensor(self, test_sensors: list[BaseSensor]):
        """Test getting a specific sensor."""
        generator = BatchGenerator(test_sensors)

        sensor = generator.get_sensor(test_sensors[0].config.sensor_id)

        assert sensor is not None
        assert sensor.config.sensor_id == test_sensors[0].config.sensor_id


class TestBuildingOrchestrator:
    """Test BuildingOrchestrator."""

    def test_orchestrator_creation(
        self, test_sensors: list[BaseSensor], sample_building_config: BuildingConfig
    ):
        """Test creating an orchestrator."""
        orchestrator = BuildingOrchestrator(
            building_config=sample_building_config,
            sensors=test_sensors,
        )

        assert orchestrator.sensor_count == len(test_sensors)
        assert orchestrator.is_streaming is False

    def test_orchestrator_generate_readings(
        self,
        test_sensors: list[BaseSensor],
        sample_building_config: BuildingConfig,
        fixed_timestamp: datetime,
    ):
        """Test generating readings from orchestrator."""
        orchestrator = BuildingOrchestrator(
            building_config=sample_building_config,
            sensors=test_sensors,
        )

        readings = orchestrator.generate_readings(fixed_timestamp)

        assert len(readings) == len(test_sensors)

    def test_orchestrator_add_remove_sensor(
        self, test_sensors: list[BaseSensor], sample_building_config: BuildingConfig
    ):
        """Test adding and removing sensors."""
        orchestrator = BuildingOrchestrator(
            building_config=sample_building_config,
            sensors=test_sensors[:5],
        )

        initial_count = orchestrator.sensor_count

        # Add sensor
        orchestrator.add_sensor(test_sensors[5])
        assert orchestrator.sensor_count == initial_count + 1

        # Remove sensor
        removed = orchestrator.remove_sensor(test_sensors[5].config.sensor_id)
        assert removed is True
        assert orchestrator.sensor_count == initial_count

    def test_orchestrator_get_sensors_by_system(
        self, test_sensors: list[BaseSensor], sample_building_config: BuildingConfig
    ):
        """Test getting sensors by system."""
        orchestrator = BuildingOrchestrator(
            building_config=sample_building_config,
            sensors=test_sensors,
        )

        hvac_sensors = orchestrator.get_sensors_by_system(BuildingSystem.HVAC)

        assert len(hvac_sensors) >= 1
        for sensor in hvac_sensors:
            assert sensor.config.system == BuildingSystem.HVAC

    def test_orchestrator_stream_interval(
        self, test_sensors: list[BaseSensor], sample_building_config: BuildingConfig
    ):
        """Test setting stream interval."""
        orchestrator = BuildingOrchestrator(
            building_config=sample_building_config,
            sensors=test_sensors,
        )

        orchestrator.stream_interval = 30.0
        assert orchestrator.stream_interval == 30.0

    def test_orchestrator_add_streaming_adapter(
        self, test_sensors: list[BaseSensor], sample_building_config: BuildingConfig
    ):
        """Test adding streaming adapter."""
        orchestrator = BuildingOrchestrator(
            building_config=sample_building_config,
            sensors=test_sensors,
        )

        adapter = InMemoryAdapter()
        orchestrator.add_streaming_adapter(adapter)

        assert len(orchestrator._streaming_adapters) == 1

    def test_orchestrator_get_status(
        self, test_sensors: list[BaseSensor], sample_building_config: BuildingConfig
    ):
        """Test getting orchestrator status."""
        orchestrator = BuildingOrchestrator(
            building_config=sample_building_config,
            sensors=test_sensors,
        )

        status = orchestrator.get_status()

        assert "building_name" in status
        assert "sensor_count" in status
        assert status["sensor_count"] == len(test_sensors)
        assert "is_streaming" in status
        assert status["is_streaming"] is False
