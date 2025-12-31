from unittest.mock import MagicMock, patch

import pytest

from services.thingsboard_bridge.client import ThingsBoardClient


@pytest.fixture
def mock_httpx():
    with patch("services.thingsboard_bridge.client.httpx") as mock:
        yield mock

@pytest.fixture
def client(mock_httpx):
    # Mock login response
    mock_response = MagicMock()
    mock_response.json.return_value = {"token": "fake-token"}
    mock_response.status_code = 200
    mock_httpx.post.return_value = mock_response
    
    return ThingsBoardClient()

def test_authenticate(client, mock_httpx):
    # Trigger auth
    headers = client._get_headers()
    
    assert headers["X-Authorization"] == "Bearer fake-token"
    mock_httpx.post.assert_called_with(
        f"{client.base_url}/api/auth/login",
        json={"username": client.username, "password": client.password}
    )

def test_get_device_id_by_name_found(client, mock_httpx):
    # Mock get response
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"id": {"id": "device-123"}}
    mock_httpx.get.return_value = mock_response
    
    device_id = client._get_device_id_by_name("SENSOR_01")
    assert device_id == "device-123"

def test_get_device_id_by_name_not_found(client, mock_httpx):
    # Mock 404 response
    mock_response = MagicMock()
    mock_response.status_code = 404
    mock_httpx.get.return_value = mock_response
    
    device_id = client._get_device_id_by_name("UNKNOWN_SENSOR")
    assert device_id is None

def test_post_telemetry(client, mock_httpx):
    # Pre-populate cache to avoid get_or_create calls
    client.device_token_cache["SENSOR_01"] = "access-token-123"
    
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_httpx.post.return_value = mock_response
    
    client.post_telemetry("SENSOR_01", 1234567890, 25.5)
    
    # Verify call
    args, kwargs = mock_httpx.post.call_args
    assert "api/v1/access-token-123/telemetry" in args[0]
    assert kwargs["json"] == {"ts": 1234567890, "values": {"value": 25.5}}

def test_create_alarm(client, mock_httpx):
    client.device_id_cache["SENSOR_01"] = "device-123"
    
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_httpx.post.return_value = mock_response
    
    client.create_alarm("SENSOR_01", "High Temp", "CRITICAL", "ACTIVE_UNACK", "Temperature is high")
    
    # Verify call
    args, kwargs = mock_httpx.post.call_args
    assert "api/alarm" in args[0]
    assert kwargs["json"]["originator"] == {"id": "device-123", "entityType": "DEVICE"}
    assert kwargs["json"]["severity"] == "CRITICAL"
    assert kwargs["json"]["status"] == "ACTIVE_UNACK"

def test_save_device_attributes(client, mock_httpx):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_httpx.post.return_value = mock_response
    
    attributes = {"key": "value"}
    client.save_device_attributes("device-123", attributes)
    
    # Verify call
    args, kwargs = mock_httpx.post.call_args
    assert "api/plugins/telemetry/DEVICE/device-123/attributes/SERVER_SCOPE" in args[0]
    assert kwargs["json"] == attributes

def test_save_device_attributes_by_name(client, mock_httpx):
    # Mock device ID lookup
    client.device_id_cache["SENSOR_01"] = "device-123"
    
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_httpx.post.return_value = mock_response
    
    attributes = {"key": "value"}
    client.save_device_attributes_by_name("SENSOR_01", attributes)
    
    # Verify call
    args, kwargs = mock_httpx.post.call_args
    assert "api/plugins/telemetry/DEVICE/device-123/attributes/SERVER_SCOPE" in args[0]
    assert kwargs["json"] == attributes

