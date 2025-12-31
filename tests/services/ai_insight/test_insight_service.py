import uuid
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from common.events import AlertCreatedEvent
from services.ai_insight.models import AlertInsight, Anomaly, RawReading
from services.ai_insight.service import InsightService


@pytest.fixture
def mock_kafka_consumer():
    with patch("services.ai_insight.service.KafkaConsumerAdapter") as mock:
        yield mock

@pytest.fixture
def mock_kafka_producer():
    with patch("services.ai_insight.service.KafkaProducerAdapter") as mock:
        yield mock

@pytest.fixture
def mock_db_context():
    with patch("services.ai_insight.service.get_postgres_context") as mock_pg, \
         patch("services.ai_insight.service.get_timescale_context") as mock_ts:
        yield mock_pg, mock_ts

@pytest.fixture
def mock_db_functions():
    with patch("services.ai_insight.service.get_recent_readings") as mock_readings, \
         patch("services.ai_insight.service.get_recent_anomalies") as mock_anomalies, \
         patch("services.ai_insight.service.save_insight") as mock_save:
        yield mock_readings, mock_anomalies, mock_save

def test_insight_service_flow(
    mock_kafka_consumer, mock_kafka_producer, mock_db_context, mock_db_functions
):
    # Setup mocks
    mock_consumer_instance = mock_kafka_consumer.return_value
    mock_producer_instance = mock_kafka_producer.return_value
    mock_pg_context, mock_ts_context = mock_db_context
    mock_readings, mock_anomalies, mock_save = mock_db_functions
    
    # Mock DB sessions
    mock_pg_session = MagicMock()
    mock_ts_session = MagicMock()
    mock_pg_context.return_value.__enter__.return_value = mock_pg_session
    mock_ts_context.return_value.__enter__.return_value = mock_ts_session
    
    # Mock data
    alert_event = AlertCreatedEvent(
        alertId=str(uuid.uuid4()),
        sensorId="LEAK_SENSOR_01",
        system="plumbing",
        floor=1,
        location="Basement",
        severity="HIGH",
        priorityScore=0.95,
        message="Leak detected",
        recommendedAction="Check valve",
        status="NEW",
        detectionMethod="EWMA",
        timestamp=datetime.now(),
        lastUpdatedAt=datetime.now()
    )
    
    mock_consumer_instance.consume.return_value = [alert_event.model_dump(mode="json")]
    
    mock_readings.return_value = [
        RawReading(
            timestamp=datetime.now(),
            sensor_id="LEAK_SENSOR_01",
            value=3.5,
            metadata_={"unit": "L/m"}
        )
    ]
    mock_anomalies.return_value = [
        Anomaly(timestamp=datetime.now(), sensor_id="LEAK_SENSOR_01", confidence=0.95)
    ]
    
    # Run service
    service = InsightService()
    service.run()
    
    # Verify interactions
    mock_consumer_instance.consume.assert_called()
    mock_readings.assert_called_with(mock_ts_session, "LEAK_SENSOR_01")
    mock_anomalies.assert_called_with(mock_ts_session, "LEAK_SENSOR_01")
    mock_producer_instance.send.assert_called()
    
    # Verify save_insight was called with correct data
    assert mock_save.call_count == 1
    saved_insight = mock_save.call_args[0][1]
    assert isinstance(saved_insight, AlertInsight)
    assert saved_insight.alert_id == uuid.UUID(alert_event.alertId)
    assert "Water flow at Basement" in saved_insight.summary
    assert saved_insight.likely_cause == "Possible slow water leak or valve left partially open."
