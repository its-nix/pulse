"""
Ingestion Service - Data validation and persistence layer.

Responsibilities:
- Consumes raw sensor data from sensor.readings topic
- Validates message structure using Pydantic schemas
- Persists to TimescaleDB raw_readings table (5-year retention)

Note: After Kafka simplification, this service no longer publishes to sensor.normalized.
Other services (anomaly, thingsboard-bridge) consume directly from sensor.readings.
"""

import logging
import os

from common.config import get_ingestion_service_config
from common.db import get_db_context
from common.events import SensorReadingEvent
from common.kafka import KafkaConsumerAdapter
from common.models import RawReading

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main():
    """Main ingestion service loop."""
    config = get_ingestion_service_config()

    consume_topic = config.kafka_topic_sensor_readings

    consumer = KafkaConsumerAdapter(
        topic=consume_topic,
        bootstrap_servers=config.kafka_bootstrap_servers,
        group_id=config.kafka_group_id
    )

    logger.info(f"Starting ingestion service, consuming from {consume_topic}")
    logger.info(f"Database: {config.database_url.split('@')[1]}")  # Log without credentials

    try:
        for message in consumer.consume():
            try:
                # Validate message structure
                event = SensorReadingEvent(**message)

                # Persist to TimescaleDB
                with get_db_context(config) as session:
                    reading = RawReading(
                        timestamp=event.timestamp,
                        sensor_id=event.sensorId,
                        system=event.system,
                        value=event.value,
                        meta_data=event.metadata
                    )
                    session.add(reading)
                    # Auto-commit on context exit

                logger.debug(
                    f"Ingested reading: {event.sensorId} = {event.value} at {event.timestamp}"
                )

            except Exception as e:
                logger.error(f"Error processing message: {e}", exc_info=True)
                # Continue processing next message (don't crash on bad data)

    except KeyboardInterrupt:
        logger.info("Shutting down ingestion service...")
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
