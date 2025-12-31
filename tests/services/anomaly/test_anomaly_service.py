from unittest.mock import MagicMock, patch

from services.anomaly.main import main


@patch("services.anomaly.main.KafkaProducerAdapter")
@patch("services.anomaly.main.KafkaConsumerAdapter")
@patch("services.anomaly.main.get_db_context")
def test_anomaly_service_flow(
    mock_get_db_context, mock_kafka_consumer_cls, mock_kafka_producer_cls
):
    # Setup mocks
    mock_consumer_instance = mock_kafka_consumer_cls.return_value
    mock_producer_instance = mock_kafka_producer_cls.return_value

    # Sample messages to trigger anomaly
    # We need enough messages to trigger the detector (3 consecutive drifts)
    # Baseline: 1.0
    # Drift: 5.0 (drift > 1.0)
    messages = [
        {
            "timestamp": "2025-12-01T10:00:00Z",
            "sensorId": "LEAK_SENSOR_01",
            "system": "plumbing",
            "value": 1.0,
        },
        {
            "timestamp": "2025-12-01T10:00:05Z",
            "sensorId": "LEAK_SENSOR_01",
            "system": "plumbing",
            "value": 5.0,
        },
        {
            "timestamp": "2025-12-01T10:00:10Z",
            "sensorId": "LEAK_SENSOR_01",
            "system": "plumbing",
            "value": 5.0,
        },
        {
            "timestamp": "2025-12-01T10:00:15Z",
            "sensorId": "LEAK_SENSOR_01",
            "system": "plumbing",
            "value": 5.0,
        },
    ]

    mock_consumer_instance.consume.return_value = iter(messages)

    # Mock DB session
    mock_session = MagicMock()
    mock_get_db_context.return_value.__enter__.return_value = mock_session
    
    # Ensure query returns None so detector starts fresh
    mock_session.query.return_value.filter.return_value.first.return_value = None

    # Run main
    main()

    # Verify DB interaction
    # Should be called once for the anomaly
    assert mock_session.add.called
    assert mock_session.add.call_count == 1
    args, _ = mock_session.add.call_args
    anomaly = args[0]

    assert anomaly.sensor_id == "LEAK_SENSOR_01"
    assert anomaly.metric == "water_flow"
    assert anomaly.detection_method == "ewma_drift"

    # Verify Producer interaction
    assert mock_producer_instance.send.called
    assert mock_producer_instance.send.call_count == 1
    args, _ = mock_producer_instance.send.call_args
    topic, payload = args
    assert topic == "anomalies.detected"
    assert payload["sensorId"] == "LEAK_SENSOR_01"
    assert payload["metric"] == "water_flow"
    assert payload["confidence"] > 0.5
