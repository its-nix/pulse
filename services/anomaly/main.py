"""
Anomaly Service - ML algorithm execution engine.

Responsibilities:
- Consumes sensor data from sensor.readings topic
- Applies custom ML algorithms (EWMA drift detection in M1)
- Maintains stateful detection state in detector_states table
- Writes anomalies to TimescaleDB anomalies table
- Publishes anomaly events to anomalies.detected topic

Future: Isolation Forest, vibration analysis, THD monitoring, RUL estimation
"""

import logging
from datetime import datetime

from common.config import get_anomaly_service_config
from common.db import get_db_context
from common.events import AnomalyDetectedEvent, SensorReadingEvent
from common.kafka import KafkaConsumerAdapter, KafkaProducerAdapter
from common.models import Anomaly
from services.anomaly.detector import EWMADetector

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main():
    """Main anomaly detection service loop."""
    config = get_anomaly_service_config()

    consume_topic = config.kafka_topic_sensor_readings  # Changed from sensor.normalized
    produce_topic = config.kafka_topic_anomalies_detected

    consumer = KafkaConsumerAdapter(
        topic=consume_topic,
        bootstrap_servers=config.kafka_bootstrap_servers,
        group_id=config.kafka_group_id
    )

    producer = KafkaProducerAdapter(
        bootstrap_servers=config.kafka_bootstrap_servers
    )

    detector = EWMADetector()

    logger.info(f"Starting anomaly service")
    logger.info(f"Consuming from: {consume_topic}")
    logger.info(f"Publishing to: {produce_topic}")
    logger.info(f"Database: {config.database_url.split('@')[1]}")

    try:
        for message in consumer.consume():
            try:
                # Validate and parse sensor reading
                event = SensorReadingEvent(**message)

                with get_db_context(config) as session:
                    # Run EWMA drift detection
                    confidence = detector.process_reading(
                        sensor_id=event.sensorId,
                        value=event.value,
                        db_session=session
                    )

                    if confidence:
                        logger.info(
                            f"Anomaly detected: {event.sensorId} = {event.value} "
                            f"(confidence: {confidence:.3f})"
                        )

                        # Determine metric based on sensor type
                        # TODO: Make this configurable per sensor type
                        if "LEAK" in event.sensorId:
                            metric = "water_flow"
                        elif "TEMP" in event.sensorId:
                            metric = "temperature"
                        elif "CURRENT" in event.sensorId:
                            metric = "current"
                        else:
                            metric = "value"

                        # Create anomaly event
                        anomaly_event = AnomalyDetectedEvent(
                            timestamp=event.timestamp,
                            sensorId=event.sensorId,
                            system=event.system,
                            detectionMethod="ewma_drift",
                            confidence=confidence,
                            metric=metric,
                            extra={"baseline": detector._get_baseline(event.sensorId, session)}
                        )

                        # Persist anomaly to TimescaleDB
                        anomaly = Anomaly(
                            timestamp=anomaly_event.timestamp,
                            sensor_id=anomaly_event.sensorId,
                            system=anomaly_event.system,
                            detection_method=anomaly_event.detectionMethod,
                            confidence=anomaly_event.confidence,
                            metric=anomaly_event.metric,
                            extra=anomaly_event.extra
                        )
                        session.add(anomaly)

                        # Publish to Kafka
                        producer.send(produce_topic, anomaly_event.model_dump(mode='json'))

            except Exception as e:
                logger.error(f"Error processing message: {e}", exc_info=True)
                # Continue processing next message

    except KeyboardInterrupt:
        logger.info("Shutting down anomaly service...")
    finally:
        consumer.close()
        producer.close()


if __name__ == "__main__":
    main()
