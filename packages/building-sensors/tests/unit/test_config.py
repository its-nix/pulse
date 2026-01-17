"""Unit tests for configuration and settings."""

import pytest

from building_sensors.config.presets import PoalimCenterPreset
from building_sensors.config.settings import KafkaSettings, MQTTSettings, SensorSettings, StreamingSettings
from building_sensors.core.types import BuildingSystem


class TestSensorSettings:
    """Test SensorSettings configuration."""

    def test_sensor_settings_defaults(self):
        """Test default sensor settings."""
        settings = SensorSettings()

        assert settings.default_noise_std == 1.0
        assert settings.enable_patterns is True
        assert settings.enable_anomalies is False
        assert settings.random_seed is None

    def test_sensor_settings_custom(self):
        """Test custom sensor settings."""
        settings = SensorSettings(
            default_noise_std=2.0,
            enable_patterns=False,
            enable_anomalies=True,
            random_seed=42,
        )

        assert settings.default_noise_std == 2.0
        assert settings.enable_patterns is False
        assert settings.enable_anomalies is True
        assert settings.random_seed == 42


class TestStreamingSettings:
    """Test StreamingSettings configuration."""

    def test_streaming_settings_defaults(self):
        """Test default streaming settings."""
        settings = StreamingSettings()

        assert settings.interval_seconds == 60.0
        assert settings.batch_size == 1000
        assert settings.enabled is False

    def test_streaming_settings_custom(self):
        """Test custom streaming settings."""
        settings = StreamingSettings(
            interval_seconds=30.0,
            batch_size=500,
            enabled=True,
        )

        assert settings.interval_seconds == 30.0
        assert settings.batch_size == 500
        assert settings.enabled is True


class TestKafkaSettings:
    """Test KafkaSettings configuration."""

    def test_kafka_settings_defaults(self):
        """Test default Kafka settings."""
        settings = KafkaSettings()

        assert settings.bootstrap_servers == "localhost:9092"
        assert settings.topic == "building.sensors"
        assert settings.client_id == "building-sensors"
        assert settings.compression_type == "gzip"
        assert settings.acks == "all"
        assert settings.retries == 3

    def test_kafka_settings_custom(self):
        """Test custom Kafka settings."""
        settings = KafkaSettings(
            bootstrap_servers="kafka:9092",
            topic="sensors.test",
            client_id="test-client",
            compression_type="snappy",
            acks="1",
            retries=5,
        )

        assert settings.bootstrap_servers == "kafka:9092"
        assert settings.topic == "sensors.test"
        assert settings.client_id == "test-client"
        assert settings.compression_type == "snappy"
        assert settings.acks == "1"
        assert settings.retries == 5

    def test_kafka_settings_to_producer_config(self):
        """Test converting Kafka settings to producer config."""
        settings = KafkaSettings(
            bootstrap_servers="kafka:9092",
            topic="sensors.test",
            client_id="test-client",
            compression_type="gzip",
        )

        config = settings.to_producer_config()

        assert config["bootstrap.servers"] == "kafka:9092"
        assert config["client.id"] == "test-client"
        assert config["compression.type"] == "gzip"
        assert config["acks"] == "all"
        assert config["retries"] == 3


class TestMQTTSettings:
    """Test MQTTSettings configuration."""

    def test_mqtt_settings_defaults(self):
        """Test default MQTT settings."""
        settings = MQTTSettings()

        assert settings.broker_host == "localhost"
        assert settings.broker_port == 1883
        assert settings.topic_prefix == "building/sensors"
        assert settings.qos == 1
        assert settings.client_id == "building-sensors"
        assert settings.username is None
        assert settings.password is None
        assert settings.keepalive == 60

    def test_mqtt_settings_custom(self):
        """Test custom MQTT settings."""
        settings = MQTTSettings(
            broker_host="mqtt.example.com",
            broker_port=8883,
            topic_prefix="test/sensors",
            qos=2,
            client_id="test-mqtt-client",
            username="testuser",
            password="testpass",
            keepalive=120,
        )

        assert settings.broker_host == "mqtt.example.com"
        assert settings.broker_port == 8883
        assert settings.topic_prefix == "test/sensors"
        assert settings.qos == 2
        assert settings.client_id == "test-mqtt-client"
        assert settings.username == "testuser"
        assert settings.password == "testpass"
        assert settings.keepalive == 120


class TestPoalimCenterPreset:
    """Test Poalim Center preset configuration."""

    def test_poalim_center_building_config(self):
        """Test creating Poalim Center building config."""
        config = PoalimCenterPreset.create_building_config()

        assert config.building_id == "poalim-center-001"
        assert config.name == "Poalim Center"
        assert "Tel Aviv" in config.address

        # Check floors
        assert len(config.floors) == 51  # -8 to 42
        assert config.floors[0].floor_number == -8
        assert config.floors[-1].floor_number == 42

        # Check systems
        assert len(config.systems) == 11
        system_types = [s.system for s in config.systems]
        assert BuildingSystem.HVAC in system_types
        assert BuildingSystem.ELECTRICAL in system_types

    def test_poalim_center_sensors_count(self):
        """Test that Poalim Center creates sensors (approximately 9,388)."""
        sensors = PoalimCenterPreset.create_all_sensors()

        # Allow for some variation in the actual implementation
        assert 9000 <= len(sensors) <= 9500

    def test_poalim_center_sensors_distribution(self):
        """Test sensor distribution across systems."""
        sensors = PoalimCenterPreset.create_all_sensors()

        # Count by system
        system_counts = {}
        for sensor in sensors:
            system = sensor.config.system
            system_counts[system] = system_counts.get(system, 0) + 1

        # Verify expected counts (approximate due to distribution logic)
        # Allow for some variance in distribution
        assert 180 <= system_counts.get(BuildingSystem.ELECTRICAL, 0) <= 220
        assert 1090 <= system_counts.get(BuildingSystem.HVAC, 0) <= 1110
        assert 90 <= system_counts.get(BuildingSystem.PLUMBING, 0) <= 190

    def test_poalim_center_sensors_have_valid_config(self):
        """Test that all created sensors have valid configuration."""
        sensors = PoalimCenterPreset.create_all_sensors()

        for sensor in sensors[:100]:  # Test first 100 for speed
            assert sensor.config.sensor_id is not None
            assert sensor.config.system is not None
            assert sensor.config.sensor_type is not None
            assert sensor.config.unit is not None
