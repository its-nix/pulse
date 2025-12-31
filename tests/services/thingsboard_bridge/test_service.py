import uuid
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from common.events import (
    AlertCreatedEvent,
    AlertUpdatedEvent,
    InsightGeneratedEvent,
    SensorReadingEvent,
)
from services.thingsboard_bridge.main import (
    get_sensor_metadata,
    process_alert_updates,
    process_alerts,
    process_insights,
    process_telemetry,
)


@pytest.fixture
def mock_kafka_consumer():
    with patch("services.thingsboard_bridge.main.KafkaConsumerAdapter") as mock:
        yield mock

@pytest.fixture
def mock_tb_client():
    with patch("services.thingsboard_bridge.main.tb_client") as mock:
        yield mock

@pytest.fixture
def mock_get_metadata():
    with patch("services.thingsboard_bridge.main.get_sensor_metadata") as mock:
        yield mock

def test_process_telemetry(mock_kafka_consumer, mock_tb_client, mock_get_metadata):
    # Setup mock data
    event = SensorReadingEvent(
        timestamp=datetime.now(),
        sensorId="SENSOR_01",
        system="hvac",
        value=25.5,
        unit="C",
        metadata={"unit": "C"}
    )
    
    # Mock consumer to yield one message
    mock_consumer_instance = mock_kafka_consumer.return_value
    mock_consumer_instance.consume.return_value = [event.model_dump(mode="json")]
    
    # Mock metadata
    mock_get_metadata.return_value = {"system": "hvac", "floor": 1, "location": "room"}
    
    # Mock client cache miss then hit
    mock_tb_client.device_token_cache = {}
    
    # Run function
    process_telemetry()
    
    # Verify interactions
    mock_get_metadata.assert_called_with("SENSOR_01")
    mock_tb_client.get_or_create_device.assert_called_with("SENSOR_01", "hvac", 1, "room")
    mock_tb_client.post_telemetry.assert_called()

def test_process_alerts(mock_kafka_consumer, mock_tb_client):
    # Setup mock data
    event = AlertCreatedEvent(
        alertId=str(uuid.uuid4()),
        sensorId="SENSOR_01",
        system="hvac",
        floor=1,
        location="room",
        severity="HIGH",
        priorityScore=0.9,
        message="High temp",
        recommendedAction="Check AC",
        status="NEW",
        detectionMethod="EWMA",
        timestamp=datetime.now(),
        lastUpdatedAt=datetime.now()
    )
    
    # Mock consumer
    mock_consumer_instance = mock_kafka_consumer.return_value
    mock_consumer_instance.consume.return_value = [event.model_dump(mode="json")]
    
    # Run function
    process_alerts()
    
    # Verify interactions
    mock_tb_client.create_alarm.assert_called()
    # call_args is a tuple (args, kwargs)
    _, kwargs = mock_tb_client.create_alarm.call_args
    assert kwargs["sensor_id"] == "SENSOR_01"
    assert kwargs["severity"] == "CRITICAL"  # 0.9 priority -> CRITICAL
    assert kwargs["details"]["message"] == "High temp"

def test_process_insights(mock_kafka_consumer, mock_tb_client):
    # Setup mock data
    event = InsightGeneratedEvent(
        alertId=str(uuid.uuid4()),
        sensorId="SENSOR_01",
        summary="Insight summary",
        likelyCause="Cause",
        recommendedAction="Action",
        severityRationale="Rationale",
        confidenceExplanation="Confidence",
        generatedAt=datetime.now()
    )
    
    # Mock consumer
    mock_consumer_instance = mock_kafka_consumer.return_value
    mock_consumer_instance.consume.return_value = [event.model_dump(mode="json")]
    
    # Run function
    process_insights()
    
    # Verify interactions
    mock_tb_client.save_device_attributes_by_name.assert_called()
    args, _ = mock_tb_client.save_device_attributes_by_name.call_args
    assert args[0] == "SENSOR_01"
    assert "ai_summary" in args[1]
    assert args[1]["ai_summary"] == "Insight summary"

def test_get_sensor_metadata():
    with patch("services.thingsboard_bridge.main.get_db_context") as mock_get_db:
        mock_session = MagicMock()
        mock_get_db.return_value.__enter__.return_value = mock_session
        
        # Mock result
        mock_result = MagicMock()
        mock_result.fetchone.return_value = ("hvac", 1, "room")
        mock_session.execute.return_value = mock_result
        
        result = get_sensor_metadata("SENSOR_01")
        
        assert result == {"system": "hvac", "floor": 1, "location": "room"}
        
        # Verify SQL execution
        mock_session.execute.assert_called()
        args, kwargs = mock_session.execute.call_args
        assert "SELECT system, floor, location FROM sensors" in str(args[0])
        if "sensor_id" in kwargs:
            assert kwargs["sensor_id"] == "SENSOR_01"
        else:
            assert args[1]["sensor_id"] == "SENSOR_01"

def test_get_sensor_metadata_not_found():
    with patch("services.thingsboard_bridge.main.get_db_context") as mock_get_db:
        mock_session = MagicMock()
        mock_get_db.return_value.__enter__.return_value = mock_session
        
        # Mock result None
        mock_result = MagicMock()
        mock_result.fetchone.return_value = None
        mock_session.execute.return_value = mock_result
        
        result = get_sensor_metadata("UNKNOWN")
        
        assert result is None

def test_process_telemetry_unknown_sensor(mock_kafka_consumer, mock_tb_client, mock_get_metadata):
    # Setup mock data
    event = SensorReadingEvent(
        timestamp=datetime.now(),
        sensorId="UNKNOWN_SENSOR",
        system="hvac",
        value=25.5,
        unit="C",
        metadata={"unit": "C"}
    )
    
    # Mock consumer
    mock_consumer_instance = mock_kafka_consumer.return_value
    mock_consumer_instance.consume.return_value = [event.model_dump(mode="json")]
    
    # Mock metadata not found
    mock_get_metadata.return_value = None
    
    # Mock client cache miss
    mock_tb_client.device_token_cache = {}
    
    # Run function
    process_telemetry()
    
    # Verify interactions
    mock_get_metadata.assert_called_with("UNKNOWN_SENSOR")
    mock_tb_client.get_or_create_device.assert_not_called()
    mock_tb_client.post_telemetry.assert_not_called()


def test_process_alert_updates(mock_kafka_consumer, mock_tb_client):
    # Setup mock data
    event = AlertUpdatedEvent(
        alertId="alert-123",
        status="ACKNOWLEDGED",
        lastUpdatedAt=datetime.now(),
    )

    # Mock consumer
    mock_consumer_instance = mock_kafka_consumer.return_value
    mock_consumer_instance.consume.return_value = [event.model_dump(mode="json")]

    # Mock get_alert_details
    with patch("services.thingsboard_bridge.main.get_alert_details") as mock_get_details:
        mock_get_details.return_value = {
            "sensor_id": "SENSOR_01",
            "detection_method": "ewma_drift",
            "severity": "HIGH",
        }

        # Run function
        process_alert_updates()

        # Verify client call
        mock_tb_client.create_alarm.assert_called_once()
        call_args = mock_tb_client.create_alarm.call_args
        assert call_args.kwargs["sensor_id"] == "SENSOR_01"
        assert call_args.kwargs["alarm_type"] == "EWMA_DRIFT"
        assert call_args.kwargs["severity"] == "CRITICAL"
        assert call_args.kwargs["status"] == "ACTIVE_ACK"
        assert call_args.kwargs["details"]["alertId"] == "alert-123"
    # Should NOT create device
    mock_tb_client.get_or_create_device.assert_not_called()
    # Should NOT post telemetry
    mock_tb_client.post_telemetry.assert_not_called()

