from unittest.mock import MagicMock, patch

from common.kafka import KafkaConsumerAdapter, KafkaProducerAdapter


@patch("common.kafka.KafkaProducer")
def test_kafka_producer_send(mock_producer_cls):
    # Setup mock
    mock_producer_instance = MagicMock()
    mock_producer_cls.return_value = mock_producer_instance
    mock_future = MagicMock()
    mock_producer_instance.send.return_value = mock_future

    # Initialize adapter (skip wait_for_kafka to avoid retry logic in tests)
    adapter = KafkaProducerAdapter(bootstrap_servers="localhost:9092", wait_for_kafka=False)

    # Test send
    topic = "test.topic"
    value = {"key": "value"}
    adapter.send(topic, value)

    # Verify
    mock_producer_instance.send.assert_called_once()
    args, kwargs = mock_producer_instance.send.call_args
    assert args[0] == topic
    assert kwargs["value"] == value

    # Verify serialization (indirectly, as we can't easily check the lambda inside the mock
    # constructor call without more complex mocking)
    # But we can check that the mock was initialized with serializers
    mock_producer_cls.assert_called_once()
    _, kwargs_init = mock_producer_cls.call_args
    assert "value_serializer" in kwargs_init
    assert "key_serializer" in kwargs_init


@patch("common.kafka.KafkaConsumer")
def test_kafka_consumer_consume(mock_consumer_cls):
    # Setup mock
    mock_consumer_instance = MagicMock()
    mock_consumer_cls.return_value = mock_consumer_instance

    # Mock messages
    msg1 = MagicMock()
    msg1.value = {"data": 1}
    msg2 = MagicMock()
    msg2.value = {"data": 2}
    mock_consumer_instance.__iter__.return_value = iter([msg1, msg2])

    # Initialize adapter (skip wait_for_kafka to avoid retry logic in tests)
    adapter = KafkaConsumerAdapter(
        topic="test.topic",
        bootstrap_servers="localhost:9092",
        group_id="test-group",
        wait_for_kafka=False,
    )

    # Test consume
    messages = list(adapter.consume())

    # Verify
    assert len(messages) == 2
    assert messages[0] == {"data": 1}
    assert messages[1] == {"data": 2}
