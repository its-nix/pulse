"""Integration tests for Kafka streaming adapter.

These tests require a running Kafka broker.
To run: docker run -d -p 9092:9092 apache/kafka:latest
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

# Check if confluent-kafka is available
try:
    from confluent_kafka import Consumer, KafkaError
    from building_sensors.streaming.kafka.adapter import KafkaStreamingAdapter

    KAFKA_AVAILABLE = True
except ImportError:
    KAFKA_AVAILABLE = False


@pytest.fixture
def kafka_config():
    """Kafka configuration for testing."""
    return {
        "bootstrap_servers": "localhost:9092",
        "topic": "test.sensor.readings",
        "client_id": "test-client",
    }


@pytest.fixture
async def kafka_adapter(kafka_config):
    """Create and connect Kafka adapter."""
    if not KAFKA_AVAILABLE:
        pytest.skip("confluent-kafka not installed")

    adapter = KafkaStreamingAdapter(
        bootstrap_servers=kafka_config["bootstrap_servers"],
        topic=kafka_config["topic"],
        client_id=kafka_config["client_id"],
    )

    try:
        await adapter.connect()
        yield adapter
    finally:
        await adapter.disconnect()


@pytest.fixture
def kafka_consumer(kafka_config):
    """Create Kafka consumer for verification."""
    if not KAFKA_AVAILABLE:
        pytest.skip("confluent-kafka not installed")

    consumer = Consumer(
        {
            "bootstrap.servers": kafka_config["bootstrap_servers"],
            "group.id": "test-consumer-group",
            "auto.offset.reset": "earliest",
        }
    )
    consumer.subscribe([kafka_config["topic"]])

    yield consumer

    consumer.close()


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


@pytest.mark.skipif(not KAFKA_AVAILABLE, reason="confluent-kafka not installed")
@pytest.mark.asyncio
async def test_kafka_adapter_connect(kafka_adapter):
    """Test connecting to Kafka."""
    assert kafka_adapter.is_connected()
    status = kafka_adapter.get_status()
    assert status["connected"] is True
    assert status["type"] == "kafka"


@pytest.mark.skipif(not KAFKA_AVAILABLE, reason="confluent-kafka not installed")
@pytest.mark.asyncio
async def test_kafka_adapter_publish_single_reading(kafka_adapter, test_sensor, kafka_consumer):
    """Test publishing a single sensor reading to Kafka."""
    timestamp = datetime(2024, 6, 17, 14, 0, 0)
    value = test_sensor.read_value(timestamp)

    reading = test_sensor.create_reading(value, timestamp)

    # Publish reading
    await kafka_adapter.publish(reading)

    # Wait a moment for message to be produced
    await asyncio.sleep(1)

    # Consume message
    msg = kafka_consumer.poll(timeout=5.0)

    assert msg is not None
    assert not msg.error()

    # Verify message content
    message_data = json.loads(msg.value().decode("utf-8"))
    assert message_data["sensor_id"] == "test_power_001"
    assert message_data["system"] == "electrical"
    assert message_data["sensor_type"] == "power_meter"
    assert isinstance(message_data["value"], (int, float))
    assert message_data["unit"] == "kW"


@pytest.mark.skipif(not KAFKA_AVAILABLE, reason="confluent-kafka not installed")
@pytest.mark.asyncio
async def test_kafka_adapter_publish_batch(kafka_adapter, test_sensor, kafka_consumer):
    """Test publishing multiple sensor readings to Kafka."""
    timestamp = datetime(2024, 6, 17, 14, 0, 0)

    # Create 10 readings
    readings = []
    for i in range(10):
        value = test_sensor.read_value(timestamp)
        reading = test_sensor.create_reading(value, timestamp)
        readings.append(reading)

    # Publish batch
    await kafka_adapter.publish_batch(readings)

    # Wait for messages to be produced
    await asyncio.sleep(2)

    # Consume messages
    messages = []
    for _ in range(10):
        msg = kafka_consumer.poll(timeout=2.0)
        if msg and not msg.error():
            messages.append(msg)

    # Should receive all 10 messages
    assert len(messages) >= 10


@pytest.mark.skipif(not KAFKA_AVAILABLE, reason="confluent-kafka not installed")
@pytest.mark.asyncio
async def test_kafka_adapter_message_format(kafka_adapter, test_sensor, kafka_consumer):
    """Test that Kafka messages have the correct format."""
    timestamp = datetime(2024, 6, 17, 14, 0, 0)
    value = test_sensor.read_value(timestamp)
    reading = test_sensor.create_reading(value, timestamp)

    await kafka_adapter.publish(reading)
    await asyncio.sleep(1)

    msg = kafka_consumer.poll(timeout=5.0)
    assert msg is not None

    message_data = json.loads(msg.value().decode("utf-8"))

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


@pytest.mark.skipif(not KAFKA_AVAILABLE, reason="confluent-kafka not installed")
@pytest.mark.asyncio
async def test_kafka_adapter_error_handling(kafka_config):
    """Test Kafka adapter error handling with invalid config."""
    # Try to connect with invalid bootstrap servers
    adapter = KafkaStreamingAdapter(
        bootstrap_servers="invalid-host:9092",
        topic="test.topic",
    )

    # Connection might not fail immediately, but publish should timeout or fail
    with pytest.raises(Exception):
        # Attempt to connect with very short timeout
        await asyncio.wait_for(adapter.connect(), timeout=2.0)


@pytest.mark.skipif(not KAFKA_AVAILABLE, reason="confluent-kafka not installed")
@pytest.mark.asyncio
async def test_kafka_adapter_disconnect(kafka_adapter):
    """Test disconnecting from Kafka."""
    assert kafka_adapter.is_connected()

    await kafka_adapter.disconnect()

    status = kafka_adapter.get_status()
    assert status["connected"] is False


@pytest.mark.skipif(not KAFKA_AVAILABLE, reason="confluent-kafka not installed")
@pytest.mark.asyncio
async def test_kafka_adapter_reconnect(kafka_adapter):
    """Test reconnecting to Kafka."""
    # Disconnect
    await kafka_adapter.disconnect()
    assert not kafka_adapter.is_connected()

    # Reconnect
    await kafka_adapter.connect()
    assert kafka_adapter.is_connected()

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
    await kafka_adapter.publish(reading)


@pytest.mark.skipif(not KAFKA_AVAILABLE, reason="confluent-kafka not installed")
@pytest.mark.asyncio
async def test_kafka_adapter_performance_batch(kafka_adapter, test_sensor):
    """Test Kafka adapter performance with large batch."""
    import time

    timestamp = datetime.now()

    # Create 1000 readings
    readings = []
    for _ in range(1000):
        value = test_sensor.read_value(timestamp)
        reading = test_sensor.create_reading(value, timestamp)
        readings.append(reading)

    # Measure publish time
    start = time.time()
    await kafka_adapter.publish_batch(readings)
    end = time.time()

    elapsed = end - start

    # Should publish 1000 readings in less than 5 seconds
    assert elapsed < 5.0

    # Verify throughput (should be > 200 messages/sec)
    throughput = len(readings) / elapsed
    assert throughput > 200


@pytest.mark.skipif(not KAFKA_AVAILABLE, reason="confluent-kafka not installed")
@pytest.mark.asyncio
async def test_kafka_adapter_with_compression(kafka_config):
    """Test Kafka adapter with compression enabled."""
    adapter = KafkaStreamingAdapter(
        bootstrap_servers=kafka_config["bootstrap_servers"],
        topic=kafka_config["topic"],
        compression_type="gzip",
    )

    await adapter.connect()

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
    await adapter.publish(reading)
    await adapter.disconnect()
