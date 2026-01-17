"""Streaming adapters for building sensor data.

Supports multiple streaming protocols:
- InMemoryAdapter: For testing and development
- KafkaStreamingAdapter: Apache Kafka (confluent-kafka)
- MQTTStreamingAdapter: MQTT protocol (paho-mqtt)
"""

from building_sensors.streaming.base import StreamingAdapter

__all__ = ["StreamingAdapter"]
