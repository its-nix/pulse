"""Building orchestrator for managing all sensors and streaming."""

import asyncio
from datetime import datetime
from typing import Any

from building_sensors.anomalies.base import AnomalyInjector
from building_sensors.core.exceptions import ConfigurationError, SensorError
from building_sensors.core.types import BuildingSystem
from building_sensors.generators.batch_generator import BatchGenerator
from building_sensors.models.base import BaseSensor
from building_sensors.models.readings import SensorReading
from building_sensors.models.topology import BuildingConfig


class BuildingOrchestrator:
    """Main orchestrator for building sensor data generation.

    Manages all sensors for a building, coordinates generation,
    handles streaming, and provides runtime control capabilities.

    This is the primary entry point for using the building-sensors package.
    """

    def __init__(
        self,
        building_config: BuildingConfig,
        sensors: list[BaseSensor] | None = None,
    ) -> None:
        """Initialize building orchestrator.

        Args:
            building_config: Building topology configuration.
            sensors: Optional pre-created sensor list. If None, sensors
                    will be created from building_config when start() is called.
        """
        self.building_config = building_config
        self._batch_generator = BatchGenerator(sensors or [])
        self._streaming_adapters: list[Any] = []  # Will use StreamingAdapterProtocol
        self._is_streaming = False
        self._stream_task: asyncio.Task | None = None
        self._stream_interval = 60.0  # Default: 1 reading per minute

    @property
    def sensor_count(self) -> int:
        """Get total sensor count."""
        return self._batch_generator.get_sensor_count()

    @property
    def is_streaming(self) -> bool:
        """Check if streaming is active."""
        return self._is_streaming

    @property
    def stream_interval(self) -> float:
        """Get streaming interval in seconds."""
        return self._stream_interval

    @stream_interval.setter
    def stream_interval(self, value: float) -> None:
        """Set streaming interval in seconds.

        Args:
            value: Interval in seconds (must be positive).

        Raises:
            ConfigurationError: If value is not positive.
        """
        if value <= 0:
            raise ConfigurationError("Stream interval must be positive")
        self._stream_interval = value

    def add_sensor(self, sensor: BaseSensor) -> None:
        """Add a sensor at runtime.

        Args:
            sensor: Sensor to add.
        """
        self._batch_generator.add_sensor(sensor)

    def remove_sensor(self, sensor_id: str) -> bool:
        """Remove a sensor at runtime.

        Args:
            sensor_id: ID of sensor to remove.

        Returns:
            True if removed, False if not found.
        """
        return self._batch_generator.remove_sensor(sensor_id)

    def get_sensor(self, sensor_id: str) -> BaseSensor | None:
        """Get a sensor by ID.

        Args:
            sensor_id: Sensor identifier.

        Returns:
            BaseSensor if found, None otherwise.
        """
        return self._batch_generator.get_sensor(sensor_id)

    def get_sensors_by_system(self, system: BuildingSystem) -> list[BaseSensor]:
        """Get all sensors for a building system.

        Args:
            system: Building system.

        Returns:
            List of sensors for the specified system.
        """
        return self._batch_generator.get_sensors_by_system(system)

    def get_sensors_by_floor(self, floor: int) -> list[BaseSensor]:
        """Get all sensors on a floor.

        Args:
            floor: Floor number.

        Returns:
            List of sensors on the specified floor.
        """
        return self._batch_generator.get_sensors_by_floor(floor)

    def get_sensors_by_zone(self, zone: str) -> list[BaseSensor]:
        """Get all sensors in a zone.

        Args:
            zone: Zone identifier.

        Returns:
            List of sensors in the specified zone.
        """
        return self._batch_generator.get_sensors_by_zone(zone)

    def inject_anomaly(
        self, sensor_id: str, anomaly: AnomalyInjector, activate: bool = True
    ) -> None:
        """Inject an anomaly into a sensor.

        Args:
            sensor_id: Sensor to inject anomaly into.
            anomaly: Anomaly injector to add.
            activate: Whether to activate the anomaly immediately.

        Raises:
            SensorError: If sensor not found.
        """
        sensor = self.get_sensor(sensor_id)
        if sensor is None:
            raise SensorError(f"Sensor not found: {sensor_id}")

        sensor.add_anomaly(anomaly)
        if activate:
            anomaly.activate()

    def inject_anomaly_bulk(
        self,
        sensor_ids: list[str],
        anomaly_factory: Any,  # Callable that returns AnomalyInjector
        activate: bool = True,
    ) -> int:
        """Inject the same type of anomaly into multiple sensors.

        Args:
            sensor_ids: List of sensor IDs to inject into.
            anomaly_factory: Callable that returns a new AnomalyInjector instance.
            activate: Whether to activate anomalies immediately.

        Returns:
            Number of sensors successfully injected.
        """
        count = 0
        for sensor_id in sensor_ids:
            try:
                anomaly = anomaly_factory()
                self.inject_anomaly(sensor_id, anomaly, activate)
                count += 1
            except SensorError:
                continue  # Skip sensors not found
        return count

    def clear_anomalies(self, sensor_id: str) -> None:
        """Clear all anomalies from a sensor.

        Args:
            sensor_id: Sensor to clear anomalies from.

        Raises:
            SensorError: If sensor not found.
        """
        sensor = self.get_sensor(sensor_id)
        if sensor is None:
            raise SensorError(f"Sensor not found: {sensor_id}")
        sensor.clear_anomalies()

    def generate_readings(self, timestamp: datetime | None = None) -> list[SensorReading]:
        """Generate readings from all sensors.

        Args:
            timestamp: Optional timestamp for readings. If None, uses current time.

        Returns:
            List of sensor readings.
        """
        return self._batch_generator.generate(timestamp)

    def generate_by_system(
        self,
        system: BuildingSystem,
        timestamp: datetime | None = None,
    ) -> list[SensorReading]:
        """Generate readings for a specific system.

        Args:
            system: Building system to generate readings for.
            timestamp: Timestamp for readings. Defaults to now.

        Returns:
            List of sensor readings for the specified system.
        """
        return self._batch_generator.generate_by_system(system, timestamp)

    def generate_by_floor(
        self, floor: int, timestamp: datetime | None = None
    ) -> list[SensorReading]:
        """Generate readings for a specific floor.

        Args:
            floor: Floor number.
            timestamp: Optional timestamp for readings.

        Returns:
            List of sensor readings for the floor.
        """
        return self._batch_generator.generate_by_floor(floor, timestamp)

    def add_streaming_adapter(self, adapter: Any) -> None:
        """Add a streaming adapter for output.

        Args:
            adapter: Streaming adapter (Kafka, MQTT, etc.).
        """
        self._streaming_adapters.append(adapter)

    def remove_streaming_adapter(self, adapter: Any) -> None:
        """Remove a streaming adapter.

        Args:
            adapter: Streaming adapter to remove.
        """
        if adapter in self._streaming_adapters:
            self._streaming_adapters.remove(adapter)

    async def start_streaming(self) -> None:
        """Start streaming sensor data to all configured adapters.

        Generates readings at the configured interval and publishes
        to all registered streaming adapters.

        Raises:
            ConfigurationError: If no streaming adapters configured.
        """
        if not self._streaming_adapters:
            raise ConfigurationError("No streaming adapters configured")

        if self._is_streaming:
            return  # Already streaming

        self._is_streaming = True
        self._stream_task = asyncio.create_task(self._stream_loop())

    async def stop_streaming(self) -> None:
        """Stop streaming sensor data."""
        if not self._is_streaming:
            return

        self._is_streaming = False
        if self._stream_task:
            self._stream_task.cancel()
            try:
                await self._stream_task
            except asyncio.CancelledError:
                pass
            self._stream_task = None

    async def _stream_loop(self) -> None:
        """Internal streaming loop."""
        while self._is_streaming:
            try:
                # Generate readings
                readings = self.generate_readings()

                # Publish to all adapters
                for adapter in self._streaming_adapters:
                    try:
                        if hasattr(adapter, "publish_batch"):
                            await adapter.publish_batch(readings)
                        else:
                            # Fallback to individual publish
                            for reading in readings:
                                await adapter.publish(reading)
                    except Exception:
                        # Log error but continue streaming
                        # In production, use proper logging
                        pass

                # Wait for next interval
                await asyncio.sleep(self._stream_interval)

            except asyncio.CancelledError:
                break
            except Exception:
                # Log error but continue streaming
                # In production, use proper logging
                await asyncio.sleep(self._stream_interval)

    def get_status(self) -> dict[str, Any]:
        """Get orchestrator status.

        Returns:
            Dictionary with orchestrator state and statistics.
        """
        metadata = self._batch_generator.get_metadata()

        return {
            "building_name": self.building_config.name,
            "building_id": self.building_config.building_id,
            "sensor_count": self.sensor_count,
            "systems": metadata.get("system_counts", {}),
            "floor_counts": metadata.get("floor_counts", {}),
            "zone_counts": metadata.get("zone_counts", {}),
            "active_anomalies": metadata.get("active_anomalies", 0),
            "is_streaming": self._is_streaming,
            "stream_interval": self._stream_interval,
            "streaming_adapter_count": len(self._streaming_adapters),
        }

    def reset(self) -> None:
        """Reset all sensors to initial state."""
        self._batch_generator.reset()

    async def shutdown(self) -> None:
        """Shutdown the orchestrator gracefully.

        Stops streaming and closes all streaming adapters.
        """
        # Stop streaming
        await self.stop_streaming()

        # Close all adapters
        for adapter in self._streaming_adapters:
            if hasattr(adapter, "close"):
                await adapter.close()

        self._streaming_adapters.clear()
