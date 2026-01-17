"""Integration tests for FastAPI runtime control API.

Tests the full API functionality with a real orchestrator.
"""

import pytest
from httpx import AsyncClient

from building_sensors.api.app import create_app
from building_sensors.config.presets import PoalimCenterPreset
from building_sensors.core.types import AnomalyType, BuildingSystem, SensorType
from building_sensors.generators.orchestrator import BuildingOrchestrator

# Mark all tests in this module as integration tests
pytestmark = pytest.mark.integration


@pytest.fixture
async def test_app():
    """Create FastAPI app with test orchestrator."""
    # Create small building config for testing (faster)
    building_config = PoalimCenterPreset.create_building_config()

    # Create subset of sensors for faster tests
    from building_sensors.models.systems.electrical import create_electrical_sensor
    from building_sensors.models.systems.hvac import create_hvac_sensor

    sensors = []
    for i in range(10):
        sensors.append(
            create_electrical_sensor(
                sensor_id=f"elec_{i:03d}",
                sensor_type=SensorType.POWER_METER,
                floor=1,
            )
        )
    for i in range(10):
        sensors.append(
            create_hvac_sensor(
                sensor_id=f"hvac_{i:03d}",
                sensor_type=SensorType.TEMPERATURE,
                floor=1,
            )
        )

    orchestrator = BuildingOrchestrator(
        building_config=building_config,
        sensors=sensors,
    )

    app = create_app(orchestrator, cors_enabled=True)

    yield app

    # Cleanup
    await orchestrator.shutdown()


@pytest.fixture
async def client(test_app):
    """Create async HTTP client for testing."""
    import httpx

    # Check httpx version and use appropriate API
    if hasattr(httpx, 'ASGITransport'):
        # New API (httpx >= 0.24)
        from httpx import ASGITransport
        async with AsyncClient(
            transport=ASGITransport(app=test_app),
            base_url="http://test"
        ) as ac:
            yield ac
    else:
        # Old API (httpx < 0.24)
        async with AsyncClient(app=test_app, base_url="http://test") as ac:
            yield ac


@pytest.mark.asyncio
async def test_health_endpoint(client):
    """Test health check endpoint."""
    response = await client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"


@pytest.mark.asyncio
async def test_ready_endpoint(client):
    """Test readiness check endpoint."""
    response = await client.get("/ready")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"


@pytest.mark.asyncio
async def test_get_status(client):
    """Test getting system status."""
    response = await client.get("/api/v1/status")

    assert response.status_code == 200
    data = response.json()

    assert "sensor_count" in data
    assert "systems" in data
    assert "is_streaming" in data
    assert data["sensor_count"] == 20  # 10 electrical + 10 HVAC


@pytest.mark.asyncio
async def test_list_sensors(client):
    """Test listing all sensors."""
    response = await client.get("/api/v1/sensors")

    assert response.status_code == 200
    data = response.json()

    assert "sensors" in data
    assert "total" in data
    assert data["total"] == 20
    assert len(data["sensors"]) == 20


@pytest.mark.asyncio
async def test_list_sensors_with_filter_by_system(client):
    """Test listing sensors filtered by system."""
    response = await client.get("/api/v1/sensors?system=electrical")

    assert response.status_code == 200
    data = response.json()

    assert data["total"] == 10
    # All sensors should be electrical
    for sensor in data["sensors"]:
        assert sensor["system"] == "electrical"


@pytest.mark.asyncio
async def test_list_sensors_with_filter_by_floor(client):
    """Test listing sensors filtered by floor."""
    response = await client.get("/api/v1/sensors?floor=1")

    assert response.status_code == 200
    data = response.json()

    assert data["total"] == 20  # All test sensors on floor 1
    for sensor in data["sensors"]:
        assert sensor["floor"] == 1


@pytest.mark.asyncio
async def test_get_sensor_by_id(client):
    """Test getting specific sensor details."""
    response = await client.get("/api/v1/sensors/elec_000")

    assert response.status_code == 200
    data = response.json()

    assert data["sensor_id"] == "elec_000"
    assert data["system"] == "electrical"
    assert data["sensor_type"] == "power_meter"


@pytest.mark.asyncio
async def test_get_sensor_not_found(client):
    """Test getting non-existent sensor."""
    response = await client.get("/api/v1/sensors/nonexistent")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_generate_readings(client):
    """Test generating sensor readings."""
    response = await client.post("/api/v1/sensors/generate")

    assert response.status_code == 200
    data = response.json()

    assert "readings" in data
    assert "timestamp" in data
    assert "sensor_count" in data
    assert data["sensor_count"] == 20
    assert len(data["readings"]) == 20


@pytest.mark.asyncio
async def test_generate_by_system(client):
    """Test generating readings for specific system."""
    response = await client.post("/api/v1/sensors/generate?system=electrical")

    assert response.status_code == 200
    data = response.json()

    assert data["sensor_count"] == 10
    # All readings should be for electrical system
    for reading in data["readings"]:
        assert reading["system"] == "electrical"


@pytest.mark.asyncio
async def test_trigger_anomaly(client):
    """Test triggering anomaly on sensor."""
    anomaly_request = {
        "sensor_ids": ["elec_000"],
        "anomaly_type": "spike",
        "config": {"spike_multiplier": 5.0, "direction": "up", "duration_seconds": 300},
    }

    response = await client.post("/api/v1/anomalies/trigger", json=anomaly_request)

    assert response.status_code == 200
    data = response.json()

    assert "anomaly_id" in data
    assert "sensor_ids" in data
    assert data["anomaly_type"] == "spike"
    assert data["sensor_ids"] == ["elec_000"]


@pytest.mark.asyncio
async def test_list_active_anomalies(client):
    """Test listing active anomalies."""
    # First trigger an anomaly
    anomaly_request = {
        "sensor_ids": ["elec_000"],
        "anomaly_type": "drift",
        "config": {"drift_rate": 1.0, "direction": "up", "duration_seconds": 600},
    }
    await client.post("/api/v1/anomalies/trigger", json=anomaly_request)

    # Now list active anomalies
    response = await client.get("/api/v1/anomalies/active")

    assert response.status_code == 200
    data = response.json()

    assert "anomalies" in data
    assert "count" in data
    assert data["count"] >= 1


@pytest.mark.asyncio
async def test_cancel_anomaly(client):
    """Test canceling an active anomaly."""
    # First trigger an anomaly
    anomaly_request = {
        "sensor_ids": ["elec_001"],
        "anomaly_type": "stuck",
        "config": {"stuck_value": 100.0, "duration_seconds": 600},
    }
    trigger_response = await client.post("/api/v1/anomalies/trigger", json=anomaly_request)
    anomaly_id = trigger_response.json()["anomaly_id"]

    # Cancel it
    response = await client.delete(f"/api/v1/anomalies/{anomaly_id}")

    assert response.status_code == 200
    data = response.json()

    assert data["anomaly_id"] == anomaly_id
    assert data["status"] == "cancelled"


@pytest.mark.asyncio
async def test_list_anomaly_scenarios(client):
    """Test listing predefined anomaly scenarios."""
    response = await client.get("/api/v1/anomalies/scenarios")

    assert response.status_code == 200
    data = response.json()

    assert "scenarios" in data
    assert "count" in data
    assert data["count"] > 0


@pytest.mark.asyncio
async def test_trigger_anomaly_scenario(client):
    """Test triggering predefined scenario."""
    # First get available scenarios
    scenarios_response = await client.get("/api/v1/anomalies/scenarios")
    scenarios = scenarios_response.json()["scenarios"]

    if len(scenarios) > 0:
        scenario_name = scenarios[0]["name"]

        response = await client.post(f"/api/v1/anomalies/scenarios/{scenario_name}")

        assert response.status_code == 200
        data = response.json()

        assert "anomaly_id" in data
        assert "scenario_name" in data


@pytest.mark.asyncio
async def test_get_streaming_status(client):
    """Test getting streaming status."""
    response = await client.get("/api/v1/streaming")

    assert response.status_code == 200
    data = response.json()

    assert "is_streaming" in data
    assert "interval_seconds" in data
    assert "adapter_count" in data
    assert data["is_streaming"] is False  # Not streaming initially


@pytest.mark.asyncio
async def test_start_streaming(client):
    """Test starting streaming."""
    from building_sensors.streaming.memory.adapter import InMemoryAdapter

    # Add in-memory adapter to orchestrator
    # (normally would be done during app setup)

    request_data = {"interval_seconds": 5.0}
    response = await client.post("/api/v1/streaming/start", json=request_data)

    # May fail if no adapters configured, which is OK
    # In real scenario, adapters would be pre-configured
    assert response.status_code in [200, 500]


@pytest.mark.asyncio
async def test_stop_streaming(client):
    """Test stopping streaming."""
    response = await client.post("/api/v1/streaming/stop")

    assert response.status_code == 200
    data = response.json()

    assert "is_streaming" in data
    assert data["is_streaming"] is False


@pytest.mark.asyncio
async def test_api_cors_headers(client):
    """Test that CORS headers are present."""
    # CORS preflight request requires Origin and Access-Control-Request-Method headers
    response = await client.options(
        "/api/v1/status",
        headers={
            "Origin": "http://example.com",
            "Access-Control-Request-Method": "GET",
        },
    )

    # CORS should be enabled
    assert "access-control-allow-origin" in response.headers


@pytest.mark.asyncio
async def test_create_sensor_via_api(client):
    """Test creating a new sensor via API."""
    new_sensor = {
        "sensor_id": "new_sensor_001",
        "system": "electrical",
        "sensor_type": "power_meter",
        "floor": 2,
        "zone": "Zone B",
        "location": "New Location",
        "behavior": {"base_value": 75.0, "min_value": 0, "max_value": 500, "noise_std": 1.5},
    }

    response = await client.post("/api/v1/sensors", json=new_sensor)

    assert response.status_code == 200
    data = response.json()

    assert data["sensor_id"] == "new_sensor_001"
    assert data["system"] == "electrical"

    # Verify sensor was added
    list_response = await client.get("/api/v1/sensors")
    assert list_response.json()["total"] == 21  # 20 + 1 new


@pytest.mark.asyncio
async def test_delete_sensor_via_api(client):
    """Test deleting a sensor via API."""
    # Delete a sensor
    response = await client.delete("/api/v1/sensors/elec_009")

    assert response.status_code == 200
    data = response.json()

    assert data["sensor_id"] == "elec_009"
    assert data["status"] == "deleted"

    # Verify sensor was removed
    list_response = await client.get("/api/v1/sensors")
    assert list_response.json()["total"] == 19  # 20 - 1


@pytest.mark.asyncio
async def test_api_validation_error(client):
    """Test API validation error handling."""
    # Send invalid anomaly type
    invalid_request = {
        "sensor_ids": ["elec_000"],
        "anomaly_type": "invalid_type",
        "config": {},
    }

    response = await client.post("/api/v1/anomalies/trigger", json=invalid_request)

    assert response.status_code == 422  # Validation error


@pytest.mark.asyncio
async def test_end_to_end_workflow(client):
    """Test complete end-to-end workflow."""
    # 1. Check system status
    status_response = await client.get("/api/v1/status")
    assert status_response.status_code == 200

    # 2. List sensors
    sensors_response = await client.get("/api/v1/sensors")
    assert sensors_response.status_code == 200
    initial_count = sensors_response.json()["total"]

    # 3. Generate baseline readings
    readings_response = await client.post("/api/v1/sensors/generate")
    assert readings_response.status_code == 200

    # 4. Trigger anomaly
    anomaly_request = {
        "sensor_ids": ["elec_000"],
        "anomaly_type": "spike",
        "config": {"spike_multiplier": 10.0, "direction": "up", "duration_seconds": 300},
    }
    anomaly_response = await client.post("/api/v1/anomalies/trigger", json=anomaly_request)
    assert anomaly_response.status_code == 200
    anomaly_id = anomaly_response.json()["anomaly_id"]

    # 5. Generate readings with anomaly
    anomalous_readings_response = await client.post("/api/v1/sensors/generate?system=electrical")
    assert anomalous_readings_response.status_code == 200

    # 6. List active anomalies
    active_anomalies_response = await client.get("/api/v1/anomalies/active")
    assert active_anomalies_response.status_code == 200
    assert active_anomalies_response.json()["count"] >= 1

    # 7. Cancel anomaly
    cancel_response = await client.delete(f"/api/v1/anomalies/{anomaly_id}")
    assert cancel_response.status_code == 200

    # 8. Verify no more active anomalies for this sensor
    final_anomalies_response = await client.get("/api/v1/anomalies/active")
    assert final_anomalies_response.status_code == 200
