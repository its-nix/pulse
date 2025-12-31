from unittest.mock import MagicMock, patch

from services.alert.models import Alert, Sensor
from services.alert.service import AlertService


@patch("services.alert.service.KafkaProducerAdapter")
@patch("services.alert.service.KafkaConsumerAdapter")
@patch("services.alert.service.get_db_context")
def test_alert_service_flow(
    mock_get_db_context, mock_kafka_consumer_cls, mock_kafka_producer_cls
):
    # Setup mocks
    mock_consumer_instance = mock_kafka_consumer_cls.return_value
    mock_producer_instance = mock_kafka_producer_cls.return_value

    # Sample anomaly message
    messages = [
        {
            "timestamp": "2025-12-01T10:05:00Z",
            "sensorId": "LEAK_SENSOR_01",
            "system": "plumbing",
            "detectionMethod": "ewma_drift",
            "confidence": 0.92,
            "metric": "water_flow",
            "extra": {}
        }
    ]

    mock_consumer_instance.consume.return_value = iter(messages)

    # Mock DB session
    mock_session = MagicMock()
    mock_get_db_context.return_value.__enter__.return_value = mock_session
    
    # Mock Sensor query
    mock_sensor = Sensor(
        sensor_id="LEAK_SENSOR_01",
        system="plumbing",
        floor=3,
        location="Basement pump room",
        metadata_={}
    )
    mock_session.query.return_value.filter.return_value.first.return_value = mock_sensor

    # Run service
    service = AlertService()
    service.run()

    # Verify DB interaction
    assert mock_session.add.called
    assert mock_session.add.call_count == 1
    args, _ = mock_session.add.call_args
    alert = args[0]

    assert isinstance(alert, Alert)
    assert alert.sensor_id == "LEAK_SENSOR_01"
    assert alert.severity == "HIGH"
    assert alert.priority_score == 0.92
    assert alert.floor == 3
    assert alert.location == "Basement pump room"

    # Verify Producer interaction
    assert mock_producer_instance.send.called
    assert mock_producer_instance.send.call_count == 1
    args, _ = mock_producer_instance.send.call_args
    topic, payload = args
    assert topic == "alerts.created"
    assert payload["sensorId"] == "LEAK_SENSOR_01"
    assert payload["severity"] == "HIGH"
    assert payload["priorityScore"] == 0.92
    assert payload["floor"] == 3
    assert payload["location"] == "Basement pump room"

@patch("services.alert.service.KafkaProducerAdapter")
@patch("services.alert.service.KafkaConsumerAdapter")
@patch("services.alert.service.get_db_context")
def test_alert_service_low_confidence(
    mock_get_db_context, mock_kafka_consumer_cls, mock_kafka_producer_cls
):
    # Setup mocks
    mock_consumer_instance = mock_kafka_consumer_cls.return_value
    mock_producer_instance = mock_kafka_producer_cls.return_value

    # Sample anomaly message with low confidence
    messages = [
        {
            "timestamp": "2025-12-01T10:05:00Z",
            "sensorId": "LEAK_SENSOR_01",
            "system": "plumbing",
            "detectionMethod": "ewma_drift",
            "confidence": 0.5,
            "metric": "water_flow",
            "extra": {}
        }
    ]

    mock_consumer_instance.consume.return_value = iter(messages)

    # Mock DB session
    mock_session = MagicMock()
    mock_get_db_context.return_value.__enter__.return_value = mock_session

    # Run service
    service = AlertService()
    service.run()

    # Verify DB interaction - should NOT be called
    assert not mock_session.add.called

    # Verify Producer interaction - should NOT be called
    assert not mock_producer_instance.send.called
