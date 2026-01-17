"""Kafka streaming adapter using confluent-kafka."""

import asyncio
import json
from datetime import datetime
from typing import Any

from building_sensors.core.exceptions import StreamingError
from building_sensors.models.readings import SensorReading
from building_sensors.streaming.base import StreamingAdapter

try:
    from confluent_kafka import KafkaException, Producer
except ImportError:
    Producer = None  # type: ignore
    KafkaException = Exception  # type: ignore


class KafkaStreamingAdapter(StreamingAdapter):
    """Kafka streaming adapter using confluent-kafka.

    Publishes sensor readings to Apache Kafka topics.
    Requires confluent-kafka to be installed: pip install building-sensors[kafka]
    """

    def __init__(
        self,
        bootstrap_servers: str,
        topic: str,
        client_id: str | None = None,
        config: dict[str, Any] | None = None,
    ) -> None:
        """Initialize Kafka adapter.

        Args:
            bootstrap_servers: Kafka broker addresses (e.g., "localhost:9092").
            topic: Kafka topic to publish to.
            client_id: Optional Kafka client ID. Defaults to "building-sensors".
            config: Optional additional Kafka producer config.

        Raises:
            ImportError: If confluent-kafka is not installed.
        """
        if Producer is None:
            raise ImportError(
                "confluent-kafka is required for Kafka streaming. "
                "Install with: pip install building-sensors[kafka]"
            )

        self._bootstrap_servers = bootstrap_servers
        self._topic = topic
        self._client_id = client_id or "building-sensors"
        self._config = config or {}
        self._producer: Producer | None = None
        self._connected = False
        self._publish_count = 0
        self._error_count = 0
        self._last_publish_time: datetime | None = None
        self._pending_futures: list[asyncio.Future] = []

    async def connect(self) -> None:
        """Connect to Kafka cluster.

        Raises:
            StreamingError: If connection fails.
        """
        try:
            producer_config = {
                "bootstrap.servers": self._bootstrap_servers,
                "client.id": self._client_id,
                **self._config,
            }
            self._producer = Producer(producer_config)
            self._connected = True
        except Exception as e:
            raise StreamingError(f"Failed to connect to Kafka: {e}") from e

    async def disconnect(self) -> None:
        """Disconnect from Kafka cluster."""
        if self._producer:
            # Flush pending messages
            self._producer.flush(timeout=10.0)
            self._producer = None
        self._connected = False

    async def publish(self, reading: SensorReading) -> None:
        """Publish a sensor reading to Kafka.

        Args:
            reading: Sensor reading to publish.

        Raises:
            StreamingError: If not connected or publish fails.
        """
        if not self._connected or not self._producer:
            raise StreamingError("Not connected to Kafka")

        try:
            # Convert reading to JSON
            message = reading.to_kafka_message()
            value = json.dumps(message).encode("utf-8")
            key = reading.sensor_id.encode("utf-8")

            # Create a future for this publish
            future: asyncio.Future = asyncio.Future()

            def delivery_callback(err: Any, msg: Any) -> None:
                if err:
                    self._error_count += 1
                    if not future.done():
                        future.set_exception(StreamingError(f"Delivery failed: {err}"))
                else:
                    if not future.done():
                        future.set_result(None)

            # Produce message
            self._producer.produce(
                topic=self._topic,
                key=key,
                value=value,
                callback=delivery_callback,
            )

            # Poll to trigger callbacks
            self._producer.poll(0)

            # Wait for delivery confirmation
            await future

            self._publish_count += 1
            self._last_publish_time = datetime.now()

        except KafkaException as e:
            self._error_count += 1
            raise StreamingError(f"Kafka publish failed: {e}") from e
        except Exception as e:
            self._error_count += 1
            raise StreamingError(f"Publish failed: {e}") from e

    async def publish_batch(self, readings: list[SensorReading]) -> None:
        """Publish a batch of readings efficiently.

        Args:
            readings: List of sensor readings to publish.

        Raises:
            StreamingError: If not connected or publish fails.
        """
        if not self._connected or not self._producer:
            raise StreamingError("Not connected to Kafka")

        futures: list[asyncio.Future] = []

        try:
            for reading in readings:
                # Convert reading to JSON
                message = reading.to_kafka_message()
                value = json.dumps(message).encode("utf-8")
                key = reading.sensor_id.encode("utf-8")

                # Create future for this message
                future: asyncio.Future = asyncio.Future()
                futures.append(future)

                def make_callback(f: asyncio.Future) -> Any:
                    def delivery_callback(err: Any, msg: Any) -> None:
                        if err:
                            self._error_count += 1
                            if not f.done():
                                f.set_exception(StreamingError(f"Delivery failed: {err}"))
                        else:
                            if not f.done():
                                f.set_result(None)

                    return delivery_callback

                # Produce message
                self._producer.produce(
                    topic=self._topic,
                    key=key,
                    value=value,
                    callback=make_callback(future),
                )

            # Poll to trigger callbacks
            self._producer.poll(0)

            # Wait for all deliveries
            await asyncio.gather(*futures)

            self._publish_count += len(readings)
            self._last_publish_time = datetime.now()

        except KafkaException as e:
            self._error_count += 1
            raise StreamingError(f"Kafka batch publish failed: {e}") from e
        except Exception as e:
            self._error_count += 1
            raise StreamingError(f"Batch publish failed: {e}") from e

    def is_connected(self) -> bool:
        """Check if connected to Kafka.

        Returns:
            True if connected, False otherwise.
        """
        return self._connected

    def get_status(self) -> dict[str, Any]:
        """Get adapter status.

        Returns:
            Dictionary with Kafka adapter statistics.
        """
        return {
            "adapter_type": "kafka",
            "connected": self._connected,
            "bootstrap_servers": self._bootstrap_servers,
            "topic": self._topic,
            "publish_count": self._publish_count,
            "error_count": self._error_count,
            "last_publish_time": self._last_publish_time.isoformat()
            if self._last_publish_time
            else None,
        }

    async def close(self) -> None:
        """Close the adapter and flush pending messages."""
        await self.disconnect()
