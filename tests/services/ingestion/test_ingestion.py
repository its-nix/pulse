from unittest.mock import MagicMock, patch

from services.ingestion.main import main


@patch("services.ingestion.main.KafkaProducerAdapter")
@patch("services.ingestion.main.KafkaConsumerAdapter")
@patch("services.ingestion.main.get_db_context")
def test_ingestion_flow(mock_get_db_context, mock_kafka_consumer_cls, mock_kafka_producer_cls):
    # Setup mocks
    mock_consumer_instance = mock_kafka_consumer_cls.return_value
    mock_producer_instance = mock_kafka_producer_cls.return_value
    
    # Sample message
    message = {
        "timestamp": "2025-12-01T10:00:00Z",
        "sensorId": "TEST_SENSOR",
        "system": "test_system",
        "value": 1.23,
        "unit": "L/min",
        "metadata": {"foo": "bar"}
    }
    
    # Mock consume to yield one message
    mock_consumer_instance.consume.return_value = iter([message])
    
    # Mock DB session
    mock_session = MagicMock()
    mock_get_db_context.return_value.__enter__.return_value = mock_session
    
    # Run main
    main()
    
    # Verify DB interaction
    assert mock_session.add.called
    args, _ = mock_session.add.call_args
    reading = args[0]
    
    assert reading.sensor_id == "TEST_SENSOR"
    assert reading.value == 1.23
    assert reading.meta_data == {"foo": "bar"}
    
    # Verify Producer interaction
    assert mock_producer_instance.send.called
    args, _ = mock_producer_instance.send.call_args
    topic, payload = args
    assert topic == "sensor.normalized"
    assert payload["sensorId"] == "TEST_SENSOR"
    assert payload["value"] == 1.23

@patch("services.ingestion.main.KafkaProducerAdapter")
@patch("services.ingestion.main.KafkaConsumerAdapter")
@patch("services.ingestion.main.get_db_context")
def test_ingestion_invalid_message(
    mock_get_db_context, mock_kafka_consumer_cls, mock_kafka_producer_cls
):
    # Setup mocks
    mock_consumer_instance = mock_kafka_consumer_cls.return_value
    mock_producer_instance = mock_kafka_producer_cls.return_value
    
    # Invalid message (missing timestamp)
    message = {
        "sensorId": "TEST_SENSOR",
        "system": "test_system",
        "value": 1.23
    }
    
    mock_consumer_instance.consume.return_value = iter([message])
    
    mock_session = MagicMock()
    mock_get_db_context.return_value.__enter__.return_value = mock_session
    
    # Run main
    main()
    
    # Verify DB add was NOT called
    assert not mock_session.add.called
    
    # Verify Producer send was NOT called
    assert not mock_producer_instance.send.called

