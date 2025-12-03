from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from services.synthetic_generator.generator import LeakSensor
from services.synthetic_generator.http import app


@patch("services.synthetic_generator.http.schedule_anomalies")
def test_demo_start_endpoint(mock_schedule_anomalies):
    # Setup
    generator = LeakSensor(sensor_id="TEST_SENSOR")
    # Set it to leaking initially to verify reset works
    generator.trigger_anomaly()
    assert generator.is_leaking is True
    
    app.state.generators = [generator]
    client = TestClient(app)
    
    # Call endpoint
    response = client.post("/demo/start")
    
    # Verify response
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    
    # Verify state reset (immediate)
    assert generator.is_leaking is False
    
    # Verify background task was scheduled
    mock_schedule_anomalies.assert_called_once_with([generator])


@patch("asyncio.sleep", new_callable=AsyncMock)
def test_demo_start_triggers_anomalies(mock_sleep):
    # Setup
    generator = LeakSensor(sensor_id="TEST_SENSOR")
    app.state.generators = [generator]
    
    # Call endpoint
    with TestClient(app) as client:
        response = client.post("/demo/start")
        assert response.status_code == 200
        
    # Verify sleep was called
    mock_sleep.assert_awaited_once_with(5)
    
    # Verify leak triggered
    assert generator.is_leaking is True

