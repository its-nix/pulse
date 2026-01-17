"""Integration tests for MQTT streaming adapter.

These tests require a running MQTT broker (Mosquitto).
To run: docker run -d -p 1883:1883 eclipse-mosquitto:latest
Or skip with: pytest -m "not integration"
"""

import asyncio
import json
from datetime import datetime

import pytest

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import SensorBehavior, SensorConfig
from building_sensors.models.systems.electrical import PowerMeterSensor

# Mark all tests in this module as integration tests
pytestmark = pytest.mark.integration

# Check if paho-mqtt is available
try:
    import paho.mqtt.client as mqtt
    from building_sensors.streaming.mqtt.adapter import MQTTStreamingAdapter

    MQTT_AVAILABLE = True
except ImportError:
    MQTT_AVAILABLE = False


@pytest.fixture
def mqtt_config():
    """MQTT configuration for testing."""
    return {
        "broker_host": "localhost",
        "broker_port": 1883,
        "topic_prefix": "test/building/sensors",
        "qos": 1,
    }


@pytest.fixture
async def mqtt_adapter(mqtt_config):
    """Create and connect MQTT adapter."""
    if not MQTT_AVAILABLE:
        pytest.skip("paho-mqtt not installed")

    adapter = MQTTStreamingAdapter(
        broker_host=mqtt_config["broker_host"],
        broker_port=mqtt_config["broker_port"],
        topic_prefix=mqtt_config["topic_prefix"],
        qos=mqtt_config["qos"],
    )

    try:
        await adapter.connect()
        yield adapter
    finally:
        await adapter.disconnect()


@pytest.fixture
def mqtt_subscriber(mqtt_config):
    """Create MQTT subscriber for verification."""
    if not MQTT_AVAILABLE:
        pytest.skip("paho-mqtt not installed")

    messages = []

    def on_message(client, userdata, msg):
        messages.append(msg)

    client = mqtt.Client(client_id="test-subscriber")
    client.on_message = on_message
    client.connect(mqtt_config["broker_host"], mqtt_config["broker_port"])
    client.subscribe(f"{mqtt_config['topic_prefix']}/#")
    client.loop_start()

    yield client, messages

    client.loop_stop()
    client.disconnect()


@pytest.fixture
def test_sensor():
    """Create a test sensor."""
    config = SensorConfig(
        sensor_id="test_power_001",
        system=BuildingSystem.ELECTRICAL,
        sensor_type=SensorType.POWER_METER,
        floor=1,
        zone="Test Zone",
        location="Test Location",
        unit="kW",
    )
    behavior = SensorBehavior(base_value=50.0, min_value=0, max_value=500, noise_std=1.0)
    return PowerMeterSensor(config=config, behavior=behavior)


@pytest.mark.skipif(not MQTT_AVAILABLE, reason="paho-mqtt not installed")
@pytest.mark.asyncio
async def test_mqtt_adapter_connect(mqtt_adapter):
    """Test connecting to MQTT broker."""
    assert mqtt_adapter.is_connected()
    status = mqtt_adapter.get_status()
    assert status["connected"] is True
    assert status["type"] == "mqtt"


@pytest.mark.skipif(not MQTT_AVAILABLE, reason="paho-mqtt not installed")
@pytest.mark.asyncio
async def test_mqtt_adapter_publish_single_reading(mqtt_adapter, test_sensor, mqtt_subscriber):
    """Test publishing a single sensor reading to MQTT."""
    client, messages = mqtt_subscriber

    timestamp = datetime(2024, 6, 17, 14, 0, 0)
    value = test_sensor.read_value(timestamp)
    reading = test_sensor.create_reading(value, timestamp)

    # Publish reading
    await mqtt_adapter.publish(reading)

    # Wait for message to arrive
    await asyncio.sleep(1)

    # Should have received message
    assert len(messages) > 0

    # Verify message content
    msg = messages[0]
    message_data = json.loads(msg.payload.decode("utf-8"))

    assert message_data["sensor_id"] == "test_power_001"
    assert message_data["system"] == "electrical"
    assert message_data["sensor_type"] == "power_meter"
    assert isinstance(message_data["value"], (int, float))
    assert message_data["unit"] == "kW"


@pytest.mark.skipif(not MQTT_AVAILABLE, reason="paho-mqtt not installed")
@pytest.mark.asyncio
async def test_mqtt_adapter_topic_structure(mqtt_adapter, test_sensor, mqtt_subscriber):
    """Test that MQTT topics follow expected structure."""
    client, messages = mqtt_subscriber

    timestamp = datetime.now()
    value = test_sensor.read_value(timestamp)
    reading = test_sensor.create_reading(value, timestamp)

    await mqtt_adapter.publish(reading)
    await asyncio.sleep(1)

    assert len(messages) > 0

    msg = messages[0]
    # Topic should be: test/building/sensors/{system}/{sensor_id}
    # e.g., test/building/sensors/electrical/test_power_001
    expected_topic = "test/building/sensors/electrical/test_power_001"
    assert msg.topic == expected_topic


@pytest.mark.skipif(not MQTT_AVAILABLE, reason="paho-mqtt not installed")
@pytest.mark.asyncio
async def test_mqtt_adapter_publish_batch(mqtt_adapter, test_sensor, mqtt_subscriber):
    """Test publishing multiple sensor readings to MQTT."""
    client, messages = mqtt_subscriber

    timestamp = datetime.now()

    # Create 10 readings
    readings = []
    for _ in range(10):
        value = test_sensor.read_value(timestamp)
        reading = test_sensor.create_reading(value, timestamp)
        readings.append(reading)

    # Publish batch
    await mqtt_adapter.publish_batch(readings)

    # Wait for messages to arrive
    await asyncio.sleep(2)

    # Should receive all 10 messages
    assert len(messages) >= 10


@pytest.mark.skipif(not MQTT_AVAILABLE, reason="paho-mqtt not installed")
@pytest.mark.asyncio
async def test_mqtt_adapter_message_format(mqtt_adapter, test_sensor, mqtt_subscriber):
    """Test that MQTT messages have the correct format."""
    client, messages = mqtt_subscriber

    timestamp = datetime(2024, 6, 17, 14, 0, 0)
    value = test_sensor.read_value(timestamp)
    reading = test_sensor.create_reading(value, timestamp)

    await mqtt_adapter.publish(reading)
    await asyncio.sleep(1)

    assert len(messages) > 0

    msg = messages[0]
    message_data = json.loads(msg.payload.decode("utf-8"))

    # Verify all required fields are present
    required_fields = [
        "timestamp",
        "sensor_id",
        "value",
        "system",
        "sensor_type",
        "floor",
        "zone",
        "location",
        "unit",
    ]

    for field in required_fields:
        assert field in message_data

    # Verify timestamp format (ISO 8601)
    assert "T" in message_data["timestamp"]


@pytest.mark.skipif(not MQTT_AVAILABLE, reason="paho-mqtt not installed")
@pytest.mark.asyncio
async def test_mqtt_adapter_qos(mqtt_config):
    """Test MQTT adapter with different QoS levels."""
    # Test with QoS 0 (at most once)
    adapter_qos0 = MQTTStreamingAdapter(
        broker_host=mqtt_config["broker_host"],
        broker_port=mqtt_config["broker_port"],
        topic_prefix=mqtt_config["topic_prefix"],
        qos=0,
    )

    await adapter_qos0.connect()

    config = SensorConfig(
        sensor_id="test_power_001",
        system=BuildingSystem.ELECTRICAL,
        sensor_type=SensorType.POWER_METER,
        unit="kW",
    )
    behavior = SensorBehavior(base_value=50.0, min_value=0, max_value=500, noise_std=1.0)
    sensor = PowerMeterSensor(config=config, behavior=behavior)

    timestamp = datetime.now()
    value = sensor.read_value(timestamp)
    reading = sensor.create_reading(value, timestamp)

    # Should not raise exception
    await adapter_qos0.publish(reading)
    await adapter_qos0.disconnect()

    # Test with QoS 2 (exactly once)
    adapter_qos2 = MQTTStreamingAdapter(
        broker_host=mqtt_config["broker_host"],
        broker_port=mqtt_config["broker_port"],
        topic_prefix=mqtt_config["topic_prefix"],
        qos=2,
    )

    await adapter_qos2.connect()
    await adapter_qos2.publish(reading)
    await adapter_qos2.disconnect()


@pytest.mark.skipif(not MQTT_AVAILABLE, reason="paho-mqtt not installed")
@pytest.mark.asyncio
async def test_mqtt_adapter_disconnect(mqtt_adapter):
    """Test disconnecting from MQTT broker."""
    assert mqtt_adapter.is_connected()

    await mqtt_adapter.disconnect()

    status = mqtt_adapter.get_status()
    assert status["connected"] is False


@pytest.mark.skipif(not MQTT_AVAILABLE, reason="paho-mqtt not installed")
@pytest.mark.asyncio
async def test_mqtt_adapter_reconnect(mqtt_adapter):
    """Test reconnecting to MQTT broker."""
    # Disconnect
    await mqtt_adapter.disconnect()
    assert not mqtt_adapter.is_connected()

    # Reconnect
    await mqtt_adapter.connect()
    assert mqtt_adapter.is_connected()

    # Verify can still publish
    config = SensorConfig(
        sensor_id="test_power_001",
        system=BuildingSystem.ELECTRICAL,
        sensor_type=SensorType.POWER_METER,
        unit="kW",
    )
    behavior = SensorBehavior(base_value=50.0, min_value=0, max_value=500, noise_std=1.0)
    sensor = PowerMeterSensor(config=config, behavior=behavior)

    timestamp = datetime.now()
    value = sensor.read_value(timestamp)
    reading = sensor.create_reading(value, timestamp)

    # Should not raise exception
    await mqtt_adapter.publish(reading)


@pytest.mark.skipif(not MQTT_AVAILABLE, reason="paho-mqtt not installed")
@pytest.mark.asyncio
async def test_mqtt_adapter_multiple_sensors(mqtt_adapter, mqtt_subscriber):
    """Test publishing from multiple sensors to different topics."""
    client, messages = mqtt_subscriber

    # Create sensors from different systems
    sensors = []
    for i, system in enumerate([BuildingSystem.ELECTRICAL, BuildingSystem.HVAC]):
        config = SensorConfig(
            sensor_id=f"test_sensor_{i:03d}",
            system=system,
            sensor_type=SensorType.POWER_METER if system == BuildingSystem.ELECTRICAL else SensorType.TEMPERATURE,
            unit="kW" if system == BuildingSystem.ELECTRICAL else "C",
        )
        behavior = SensorBehavior(base_value=50.0, min_value=0, max_value=500, noise_std=1.0)
        sensor = PowerMeterSensor(config=config, behavior=behavior)
        sensors.append(sensor)

    timestamp = datetime.now()

    # Publish from all sensors
    for sensor in sensors:
        value = sensor.read_value(timestamp)
        reading = sensor.create_reading(value, timestamp)
        await mqtt_adapter.publish(reading)

    await asyncio.sleep(2)

    # Should receive messages for each sensor
    assert len(messages) >= len(sensors)

    # Verify messages went to different topics
    topics = {msg.topic for msg in messages}
    assert len(topics) >= 2  # At least 2 different topics


@pytest.mark.skipif(not MQTT_AVAILABLE, reason="paho-mqtt not installed")
@pytest.mark.asyncio
async def test_mqtt_adapter_performance_batch(mqtt_adapter, test_sensor):
    """Test MQTT adapter performance with large batch."""
    import time

    timestamp = datetime.now()

    # Create 100 readings (smaller than Kafka for MQTT)
    readings = []
    for _ in range(100):
        value = test_sensor.read_value(timestamp)
        reading = test_sensor.create_reading(value, timestamp)
        readings.append(reading)

    # Measure publish time
    start = time.time()
    await mqtt_adapter.publish_batch(readings)
    end = time.time()

    elapsed = end - start

    # Should publish 100 readings in less than 3 seconds
    assert elapsed < 3.0


@pytest.mark.skipif(not MQTT_AVAILABLE, reason="paho-mqtt not installed")
@pytest.mark.asyncio
async def test_mqtt_adapter_error_handling(mqtt_config):
    """Test MQTT adapter error handling with invalid config."""
    # Try to connect with invalid broker
    adapter = MQTTStreamingAdapter(
        broker_host="invalid-host",
        broker_port=1883,
        topic_prefix="test/sensors",
    )

    # Connection should fail
    with pytest.raises(Exception):
        await asyncio.wait_for(adapter.connect(), timeout=2.0)
