import json
import logging
from typing import Any, Generator, Optional

from kafka import KafkaConsumer, KafkaProducer

logger = logging.getLogger(__name__)


class KafkaProducerAdapter:
    def __init__(self, bootstrap_servers: str):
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
    def __init__(self, topic: str, bootstrap_servers: str, group_id: str):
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
