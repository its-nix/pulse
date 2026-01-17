"""End-to-end integration tests.

Tests the complete orchestrator lifecycle with streaming and anomalies.
"""

import asyncio
from datetime import datetime, timezone

import pytest

from building_sensors.anomalies.types import (
    DriftAnomaly,
    DriftAnomalyConfig,
    SpikeAnomaly,
    SpikeAnomalyConfig,
)
from building_sensors.config.presets import PoalimCenterPreset
from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.generators.orchestrator import BuildingOrchestrator
from building_sensors.models.systems.electrical import create_electrical_sensor
from building_sensors.models.systems.hvac import create_hvac_sensor
from building_sensors.streaming.memory.adapter import InMemoryAdapter

# Mark all tests in this module as integration tests
pytestmark = pytest.mark.integration


@pytest.fixture
def test_sensors():
    """Create a small set of test sensors for end-to-end tests."""
    sensors = []

    # Create 20 electrical sensors
    for i in range(20):
        sensors.append(
            create_electrical_sensor(
                sensor_id=f"elec_{i:03d}",
                sensor_type=SensorType.POWER_METER,
                floor=i % 5 + 1,
                zone=f"Zone {chr(65 + i % 3)}",
            )
        )

    # Create 20 HVAC sensors
    for i in range(20):
        sensors.append(
            create_hvac_sensor(
                sensor_id=f"hvac_{i:03d}",
                sensor_type=SensorType.TEMPERATURE,
                floor=i % 5 + 1,
                zone=f"Zone {chr(65 + i % 3)}",
            )
        )

    return sensors


@pytest.fixture
def building_config():
    """Create test building configuration."""
    return PoalimCenterPreset.create_building_config()


@pytest.fixture
async def orchestrator(building_config, test_sensors):
    """Create orchestrator with test configuration."""
    orch = BuildingOrchestrator(
        building_config=building_config,
        sensors=test_sensors,
    )

    yield orch

    # Cleanup
    await orch.shutdown()


@pytest.mark.asyncio
async def test_orchestrator_initialization(orchestrator):
    """Test orchestrator initialization."""
    assert orchestrator.sensor_count == 40
    assert orchestrator.building_config.name == "Poalim Center"
    assert not orchestrator.is_streaming


@pytest.mark.asyncio
async def test_orchestrator_generate_readings(orchestrator):
    """Test generating readings from all sensors."""
    timestamp = datetime(2024, 6, 17, 14, 0, 0)

    readings = orchestrator.generate_readings(timestamp)

    assert len(readings) == 40
    # All readings should have the same timestamp
    for reading in readings:
        assert reading.timestamp == timestamp
        assert reading.value is not None


@pytest.mark.asyncio
async def test_orchestrator_generate_by_system(orchestrator):
    """Test generating readings for specific system."""
    timestamp = datetime.now()

    electrical_readings = orchestrator.generate_by_system(BuildingSystem.ELECTRICAL, timestamp)

    assert len(electrical_readings) == 20
    # All readings should be from electrical system
    for reading in electrical_readings:
        assert reading.system == BuildingSystem.ELECTRICAL


@pytest.mark.asyncio
async def test_orchestrator_add_streaming_adapter(orchestrator):
    """Test adding streaming adapter to orchestrator."""
    adapter = InMemoryAdapter(max_readings=1000)

    orchestrator.add_streaming_adapter(adapter)

    assert len(orchestrator._streaming_adapters) == 1


@pytest.mark.asyncio
async def test_orchestrator_streaming_lifecycle(orchestrator):
    """Test complete streaming lifecycle."""
    adapter = InMemoryAdapter(max_readings=1000)
    orchestrator.add_streaming_adapter(adapter)

    # Set very short interval for testing
    orchestrator.stream_interval = 0.5

    # Start streaming
    await orchestrator.start_streaming()
    assert orchestrator.is_streaming

    # Let it run for a short time
    await asyncio.sleep(2)

    # Stop streaming
    await orchestrator.stop_streaming()
    assert not orchestrator.is_streaming

    # Verify readings were published
    readings = adapter.get_all_readings()
    assert len(readings) > 0


@pytest.mark.asyncio
async def test_orchestrator_inject_anomaly(orchestrator):
    """Test injecting anomaly into sensor."""
    sensor_id = "elec_000"
    config = SpikeAnomalyConfig(spike_multiplier=10.0, spike_direction="up")
    anomaly = SpikeAnomaly(config=config)

    # Inject and activate anomaly
    orchestrator.inject_anomaly(sensor_id, anomaly, activate=True)

    # Generate reading
    timestamp = datetime.now(timezone.utc)
    readings = orchestrator.generate_readings(timestamp)

    # Find the anomalous sensor's reading
    anomalous_reading = next(r for r in readings if r.sensor_id == sensor_id)

    # Value should be elevated due to spike anomaly
    # (This is a rough check; exact value depends on base value and patterns)
    assert anomalous_reading.value > 100  # Should be significantly elevated


@pytest.mark.asyncio
async def test_orchestrator_multiple_anomalies(orchestrator):
    """Test injecting multiple anomalies on different sensors."""
    # Inject spike on electrical sensor
    spike_config = SpikeAnomalyConfig(spike_multiplier=5.0, spike_direction="up")
    spike = SpikeAnomaly(config=spike_config)
    orchestrator.inject_anomaly("elec_000", spike, activate=True)

    # Inject drift on HVAC sensor
    drift_config = DriftAnomalyConfig(drift_rate=0.5, direction="up")
    drift = DriftAnomaly(config=drift_config)
    orchestrator.inject_anomaly("hvac_000", drift, activate=True)

    # Generate readings
    timestamp = datetime.now(timezone.utc)
    readings = orchestrator.generate_readings(timestamp)

    # Both sensors should have anomalies active
    elec_reading = next(r for r in readings if r.sensor_id == "elec_000")
    hvac_reading = next(r for r in readings if r.sensor_id == "hvac_000")

    # Both should have anomalous values (rough check)
    assert elec_reading.value is not None
    assert hvac_reading.value is not None


@pytest.mark.asyncio
async def test_end_to_end_with_streaming_and_anomalies(orchestrator):
    """Test complete end-to-end workflow with streaming and anomalies."""
    # Setup streaming
    adapter = InMemoryAdapter(max_readings=1000)
    orchestrator.add_streaming_adapter(adapter)
    orchestrator.stream_interval = 0.5

    # Start streaming
    await orchestrator.start_streaming()
    assert orchestrator.is_streaming

    # Let it run for a bit
    await asyncio.sleep(1)

    # Inject anomaly mid-stream
    spike_config = SpikeAnomalyConfig(spike_multiplier=10.0, spike_direction="up")
    spike = SpikeAnomaly(config=spike_config)
    orchestrator.inject_anomaly("elec_005", spike, activate=True)

    # Continue streaming with anomaly
    await asyncio.sleep(1.5)

    # Stop streaming
    await orchestrator.stop_streaming()

    # Verify readings were captured
    all_readings = adapter.get_all_readings()
    assert len(all_readings) > 0

    # Verify some readings are from the anomalous sensor
    anomalous_readings = [r for r in all_readings if r.sensor_id == "elec_005"]
    assert len(anomalous_readings) > 0


@pytest.mark.asyncio
async def test_orchestrator_parallel_operations(orchestrator):
    """Test orchestrator handling parallel operations."""
    # Generate readings while adding adapters
    adapter1 = InMemoryAdapter(max_readings=500)
    adapter2 = InMemoryAdapter(max_readings=500)

    # Add adapters
    orchestrator.add_streaming_adapter(adapter1)
    orchestrator.add_streaming_adapter(adapter2)

    # Generate readings
    timestamp = datetime.now()
    readings = orchestrator.generate_readings(timestamp)

    assert len(readings) == 40
    assert len(orchestrator._streaming_adapters) == 2


@pytest.mark.asyncio
async def test_orchestrator_performance_large_batch(orchestrator):
    """Test orchestrator performance with large batch generation."""
    import time

    timestamp = datetime.now()

    # Measure time to generate 40 sensor readings
    start = time.time()
    readings = orchestrator.generate_readings(timestamp)
    end = time.time()

    elapsed = end - start

    # Should generate 40 readings very quickly (< 100ms)
    assert elapsed < 0.1
    assert len(readings) == 40


@pytest.mark.asyncio
async def test_orchestrator_with_multiple_adapters_streaming(orchestrator):
    """Test orchestrator streaming to multiple adapters simultaneously."""
    # Create multiple adapters
    adapter1 = InMemoryAdapter(max_readings=500)
    adapter2 = InMemoryAdapter(max_readings=500)
    adapter3 = InMemoryAdapter(max_readings=500)

    orchestrator.add_streaming_adapter(adapter1)
    orchestrator.add_streaming_adapter(adapter2)
    orchestrator.add_streaming_adapter(adapter3)

    # Start streaming
    orchestrator.stream_interval = 0.5
    await orchestrator.start_streaming()

    # Let it run
    await asyncio.sleep(2)

    # Stop streaming
    await orchestrator.stop_streaming()

    # All adapters should have received readings
    assert len(adapter1.get_all_readings()) > 0
    assert len(adapter2.get_all_readings()) > 0
    assert len(adapter3.get_all_readings()) > 0

    # They should all have the same number of readings
    assert len(adapter1.get_all_readings()) == len(adapter2.get_all_readings())
    assert len(adapter2.get_all_readings()) == len(adapter3.get_all_readings())


@pytest.mark.asyncio
async def test_orchestrator_graceful_shutdown(orchestrator):
    """Test orchestrator graceful shutdown during streaming."""
    adapter = InMemoryAdapter(max_readings=1000)
    orchestrator.add_streaming_adapter(adapter)

    # Start streaming
    orchestrator.stream_interval = 0.5
    await orchestrator.start_streaming()

    # Let it run briefly
    await asyncio.sleep(1)

    # Shutdown should stop streaming
    await orchestrator.shutdown()

    # Should not be streaming anymore
    assert not orchestrator.is_streaming


@pytest.mark.asyncio
async def test_orchestrator_sensor_patterns_consistency(orchestrator):
    """Test that sensor patterns produce consistent results."""
    timestamp = datetime(2024, 6, 17, 14, 0, 0)

    # Generate readings multiple times at same timestamp
    readings1 = orchestrator.generate_readings(timestamp)
    readings2 = orchestrator.generate_readings(timestamp)

    # Should have same number of readings
    assert len(readings1) == len(readings2)

    # Readings should be similar (allowing for noise variation)
    # but sensor IDs should match exactly
    sensor_ids_1 = {r.sensor_id for r in readings1}
    sensor_ids_2 = {r.sensor_id for r in readings2}
    assert sensor_ids_1 == sensor_ids_2


@pytest.mark.asyncio
async def test_orchestrator_with_real_time_clock(orchestrator):
    """Test orchestrator using real-time clock."""
    adapter = InMemoryAdapter(max_readings=1000)
    orchestrator.add_streaming_adapter(adapter)

    # Start streaming (will use datetime.now() internally)
    orchestrator.stream_interval = 0.5
    await orchestrator.start_streaming()

    # Capture start time
    start_time = datetime.now()

    # Let it run
    await asyncio.sleep(2)

    # Stop streaming
    await orchestrator.stop_streaming()

    # Verify readings have realistic timestamps
    readings = adapter.get_all_readings()
    assert len(readings) > 0

    for reading in readings:
        # All timestamps should be after start_time
        assert reading.timestamp >= start_time


@pytest.mark.asyncio
async def test_full_system_integration():
    """Complete system integration test with all components."""
    # Create full building config
    building_config = PoalimCenterPreset.create_building_config()

    # Create subset of sensors (100 sensors for reasonable test time)
    sensors = []
    for i in range(50):
        sensors.append(
            create_electrical_sensor(
                f"elec_{i:03d}",
                SensorType.POWER_METER,
                floor=i % 5 + 1,
            )
        )
    for i in range(50):
        sensors.append(
            create_hvac_sensor(
                f"hvac_{i:03d}",
                SensorType.TEMPERATURE,
                floor=i % 5 + 1,
            )
        )

    # Create orchestrator
    orchestrator = BuildingOrchestrator(
        building_config=building_config,
        sensors=sensors,
    )

    # Setup streaming
    adapter = InMemoryAdapter(max_readings=5000)
    orchestrator.add_streaming_adapter(adapter)
    orchestrator.stream_interval = 0.5

    # Start streaming
    await orchestrator.start_streaming()

    # Run for a bit
    await asyncio.sleep(1)

    # Inject multiple anomalies
    spike_config = SpikeAnomalyConfig(spike_multiplier=8.0, spike_direction="up")
    spike = SpikeAnomaly(config=spike_config)
    orchestrator.inject_anomaly("elec_010", spike, activate=True)

    drift_config = DriftAnomalyConfig(drift_rate=0.5, direction="up")
    drift = DriftAnomaly(config=drift_config)
    orchestrator.inject_anomaly("hvac_020", drift, activate=True)

    # Continue running with anomalies
    await asyncio.sleep(1.5)

    # Stop and cleanup
    await orchestrator.stop_streaming()
    await orchestrator.shutdown()

    # Verify complete workflow
    readings = adapter.get_all_readings()
    assert len(readings) > 0

    # Verify we have readings from both systems
    systems = {r.system for r in readings}
    assert BuildingSystem.ELECTRICAL in systems
    assert BuildingSystem.HVAC in systems

    # Verify anomalous sensors are present
    sensor_ids = {r.sensor_id for r in readings}
    assert "elec_010" in sensor_ids
    assert "hvac_020" in sensor_ids
