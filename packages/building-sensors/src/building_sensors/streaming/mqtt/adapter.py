"""MQTT streaming adapter using paho-mqtt."""

import asyncio
import json
from datetime import datetime
from typing import Any

from building_sensors.core.exceptions import StreamingError
from building_sensors.models.readings import SensorReading
from building_sensors.streaming.base import StreamingAdapter

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None  # type: ignore


class MQTTStreamingAdapter(StreamingAdapter):
    """MQTT streaming adapter using paho-mqtt.

    Publishes sensor readings to MQTT broker topics.
    Requires paho-mqtt to be installed: pip install building-sensors[mqtt]
    """

    def __init__(
        self,
        broker_host: str,
        broker_port: int = 1883,
        topic_prefix: str = "building/sensors",
        qos: int = 1,
        client_id: str | None = None,
        username: str | None = None,
        password: str | None = None,
    ) -> None:
        """Initialize MQTT adapter.

        Args:
            broker_host: MQTT broker hostname or IP.
            broker_port: MQTT broker port (default 1883).
            topic_prefix: Prefix for MQTT topics (default "building/sensors").
            qos: Quality of Service level (0, 1, or 2).
            client_id: Optional MQTT client ID.
            username: Optional username for authentication.
            password: Optional password for authentication.

        Raises:
            ImportError: If paho-mqtt is not installed.
        """
        if mqtt is None:
            raise ImportError(
                "paho-mqtt is required for MQTT streaming. "
                "Install with: pip install building-sensors[mqtt]"
            )

        self._broker_host = broker_host
        self._broker_port = broker_port
        self._topic_prefix = topic_prefix.rstrip("/")
        self._qos = qos
        self._client_id = client_id or "building-sensors"
        self._username = username
        self._password = password

        self._client: Any = None  # mqtt.Client
        self._connected = False
        self._publish_count = 0
        self._error_count = 0
        self._last_publish_time: datetime | None = None
        self._connect_event = asyncio.Event()

    async def connect(self) -> None:
        """Connect to MQTT broker.

        Raises:
            StreamingError: If connection fails.
        """
        try:
            self._client = mqtt.Client(client_id=self._client_id)

            # Set callbacks
            self._client.on_connect = self._on_connect
            self._client.on_disconnect = self._on_disconnect

            # Set authentication if provided
            if self._username and self._password:
                self._client.username_pw_set(self._username, self._password)

            # Connect to broker
            self._client.connect_async(self._broker_host, self._broker_port)
            self._client.loop_start()

            # Wait for connection
            try:
                await asyncio.wait_for(self._connect_event.wait(), timeout=10.0)
            except asyncio.TimeoutError:
                raise StreamingError("Connection timeout")

        except Exception as e:
            raise StreamingError(f"Failed to connect to MQTT broker: {e}") from e

    async def disconnect(self) -> None:
        """Disconnect from MQTT broker."""
        if self._client:
            self._client.loop_stop()
            self._client.disconnect()
        self._connected = False

    def _on_connect(self, client: Any, userdata: Any, flags: Any, rc: int) -> None:
        """MQTT on_connect callback."""
        if rc == 0:
            self._connected = True
            self._connect_event.set()
        else:
            self._connected = False
            self._error_count += 1

    def _on_disconnect(self, client: Any, userdata: Any, rc: int) -> None:
        """MQTT on_disconnect callback."""
        self._connected = False
        self._connect_event.clear()

    async def publish(self, reading: SensorReading) -> None:
        """Publish a sensor reading to MQTT.

        Topic format: {topic_prefix}/{system}/{sensor_id}
        Example: building/sensors/hvac/hvac_temp_001

        Args:
            reading: Sensor reading to publish.

        Raises:
            StreamingError: If not connected or publish fails.
        """
        if not self._connected or not self._client:
            raise StreamingError("Not connected to MQTT broker")

        try:
            # Build topic: {prefix}/{system}/{sensor_id}
            topic = f"{self._topic_prefix}/{reading.system.value}/{reading.sensor_id}"

            # Convert reading to JSON
            message = reading.to_kafka_message()
            payload = json.dumps(message)

            # Publish message
            result = self._client.publish(topic, payload, qos=self._qos)

            # Wait for publish to complete
            result.wait_for_publish(timeout=5.0)

            if result.rc != mqtt.MQTT_ERR_SUCCESS:
                self._error_count += 1
                raise StreamingError(f"MQTT publish failed with code {result.rc}")

            self._publish_count += 1
            self._last_publish_time = datetime.now()

        except Exception as e:
            self._error_count += 1
            raise StreamingError(f"MQTT publish failed: {e}") from e

    async def publish_batch(self, readings: list[SensorReading]) -> None:
        """Publish a batch of readings.

        Args:
            readings: List of sensor readings to publish.

        Raises:
            StreamingError: If not connected or publish fails.
        """
        if not self._connected or not self._client:
            raise StreamingError("Not connected to MQTT broker")

        try:
            for reading in readings:
                # Build topic
                topic = f"{self._topic_prefix}/{reading.system.value}/{reading.sensor_id}"

                # Convert reading to JSON
                message = reading.to_kafka_message()
                payload = json.dumps(message)

                # Publish message (non-blocking)
                self._client.publish(topic, payload, qos=self._qos)

            self._publish_count += len(readings)
            self._last_publish_time = datetime.now()

        except Exception as e:
            self._error_count += 1
            raise StreamingError(f"MQTT batch publish failed: {e}") from e

    def is_connected(self) -> bool:
        """Check if connected to MQTT broker.

        Returns:
            True if connected, False otherwise.
        """
        return self._connected

    def get_status(self) -> dict[str, Any]:
        """Get adapter status.

        Returns:
            Dictionary with MQTT adapter statistics.
        """
        return {
            "adapter_type": "mqtt",
            "connected": self._connected,
            "broker_host": self._broker_host,
            "broker_port": self._broker_port,
            "topic_prefix": self._topic_prefix,
            "qos": self._qos,
            "publish_count": self._publish_count,
            "error_count": self._error_count,
            "last_publish_time": self._last_publish_time.isoformat()
            if self._last_publish_time
            else None,
        }

    async def close(self) -> None:
        """Close the adapter."""
        await self.disconnect()
