"""
Base class for Kafka-consuming microservices.

Eliminates boilerplate: signal handling, logging setup, graceful shutdown.
All services should inherit from KafkaService.
"""

import logging
import signal
from abc import ABC, abstractmethod
from typing import Optional

from common.config import ServiceConfig
from common.kafka import KafkaConsumerAdapter, KafkaProducerAdapter


class KafkaService(ABC):
    """Abstract base class for Kafka-consuming services."""

    def __init__(self, service_name: str, config: Optional[ServiceConfig] = None):
        """
        Initialize service with name and config.

        Args:
            service_name: Service identifier for logging
            config: Service configuration (uses default if None)
        """
        self.service_name = service_name
        self.config = config or ServiceConfig()
        self.running = True
        self.logger = self._setup_logging()
        self._setup_signal_handlers()

    def _setup_logging(self) -> logging.Logger:
        """Configure logging for service."""
        logging.basicConfig(
            level=getattr(logging, self.config.log_level.upper()),
            format=f'%(asctime)s - {self.service_name} - %(levelname)s - %(message)s'
        )
        return logging.getLogger(self.service_name)

    def _setup_signal_handlers(self):
        """Setup graceful shutdown on SIGINT and SIGTERM."""
        signal.signal(signal.SIGINT, self._handle_shutdown)
        signal.signal(signal.SIGTERM, self._handle_shutdown)

    def _handle_shutdown(self, signum, frame):
        """Handle shutdown signals gracefully."""
        self.logger.info(f"Received shutdown signal, stopping {self.service_name}...")
        self.running = False

    @abstractmethod
    def process_message(self, message: dict):
        """
        Process a single Kafka message.

        Must be implemented by subclass.

        Args:
            message: Deserialized Kafka message (dict)
        """
        pass

    def run(self, consume_topic: str, produce_topic: Optional[str] = None):
        """
        Main service loop.

        Args:
            consume_topic: Kafka topic to consume from
            produce_topic: Optional Kafka topic to produce to
        """
        consumer = KafkaConsumerAdapter(
            topic=consume_topic,
            bootstrap_servers=self.config.kafka_bootstrap_servers,
            group_id=self.config.kafka_group_id
        )

        producer = None
        if produce_topic:
            producer = KafkaProducerAdapter(
                bootstrap_servers=self.config.kafka_bootstrap_servers
            )

        self.logger.info(f"Starting {self.service_name}")
        self.logger.info(f"Consuming from: {consume_topic}")
        if produce_topic:
            self.logger.info(f"Producing to: {produce_topic}")

        try:
            for message in consumer.consume():
                if not self.running:
                    break

                try:
                    self.process_message(message)
                except Exception as e:
                    self.logger.error(f"Error processing message: {e}", exc_info=True)
                    # Continue processing next message

        except KeyboardInterrupt:
            self.logger.info(f"Keyboard interrupt, shutting down {self.service_name}...")
        finally:
            consumer.close()
            if producer:
                producer.close()
            self.logger.info(f"{self.service_name} stopped")
