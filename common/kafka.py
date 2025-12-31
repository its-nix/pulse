import json
import logging
import time
from typing import Any, Generator, Optional

from kafka import KafkaConsumer, KafkaProducer
from kafka.errors import KafkaConnectionError, NoBrokersAvailable

logger = logging.getLogger(__name__)

# Retry configuration
DEFAULT_MAX_RETRIES = 30
DEFAULT_RETRY_DELAY = 2  # seconds
DEFAULT_RETRY_BACKOFF = 1.5  # exponential backoff multiplier


def _wait_for_kafka(
    bootstrap_servers: str,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_delay: float = DEFAULT_RETRY_DELAY,
    backoff: float = DEFAULT_RETRY_BACKOFF,
) -> None:
    """
    Wait for Kafka to become available by attempting to connect.
    Uses exponential backoff between retries.
    """
    delay = retry_delay
    for attempt in range(1, max_retries + 1):
        try:
            # Try to create a simple producer to test connection
            test_producer = KafkaProducer(
                bootstrap_servers=bootstrap_servers,
                request_timeout_ms=5000,
                api_version_auto_timeout_ms=5000,
            )
            test_producer.close()
            logger.info(f"Successfully connected to Kafka at {bootstrap_servers}")
            return
        except (NoBrokersAvailable, KafkaConnectionError) as e:
            logger.warning(
                f"Kafka not ready (attempt {attempt}/{max_retries}): {e}. "
                f"Retrying in {delay:.1f}s..."
            )
            time.sleep(delay)
            delay = min(delay * backoff, 30)  # Cap at 30 seconds
        except Exception as e:
            logger.warning(
                f"Unexpected error connecting to Kafka (attempt {attempt}/{max_retries}): {e}. "
                f"Retrying in {delay:.1f}s..."
            )
            time.sleep(delay)
            delay = min(delay * backoff, 30)
    
    raise RuntimeError(
        f"Could not connect to Kafka at {bootstrap_servers} after {max_retries} attempts"
    )


class KafkaProducerAdapter:
    def __init__(self, bootstrap_servers: str, wait_for_kafka: bool = True):
        self.bootstrap_servers = bootstrap_servers
        
        if wait_for_kafka:
            _wait_for_kafka(bootstrap_servers)
        
        self.producer = KafkaProducer(
            bootstrap_servers=bootstrap_servers,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
            key_serializer=lambda k: k.encode("utf-8") if k else None,
        )

    def send(self, topic: str, value: Any, key: Optional[str] = None) -> None:
        try:
            future = self.producer.send(topic, value=value, key=key)
            # Block for a short time to ensure delivery, useful for PoC reliability
            future.get(timeout=10)
            logger.debug(f"Sent message to {topic}: {value}")
        except Exception as e:
            logger.error(f"Failed to send message to {topic}: {e}")
            raise

    def close(self) -> None:
        self.producer.close()


class KafkaConsumerAdapter:
    def __init__(
        self,
        topic: str,
        bootstrap_servers: str,
        group_id: str,
        wait_for_kafka: bool = True,
    ):
        self.bootstrap_servers = bootstrap_servers
        self.topic = topic
        self.group_id = group_id
        
        if wait_for_kafka:
            _wait_for_kafka(bootstrap_servers)
        
        self.consumer = KafkaConsumer(
            topic,
            bootstrap_servers=bootstrap_servers,
            group_id=group_id,
            value_deserializer=lambda m: json.loads(m.decode("utf-8")),
            auto_offset_reset="earliest",
            enable_auto_commit=True,
        )

    def consume(self) -> Generator[Any, None, None]:
        for message in self.consumer:
            yield message.value

    def close(self) -> None:
        self.consumer.close()
