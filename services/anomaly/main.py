import logging
import os
from datetime import datetime

from common.db import get_db_context
from common.events import AnomalyDetectedEvent
from common.kafka import KafkaConsumerAdapter, KafkaProducerAdapter
from services.anomaly.detector import EWMADetector
from services.anomaly.models import Anomaly

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def main():
    bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    consume_topic = "sensor.normalized"
    produce_topic = "anomalies.detected"
    group_id = "anomaly-service-group"
    
    consumer = KafkaConsumerAdapter(
        topic=consume_topic, 
        bootstrap_servers=bootstrap_servers, 
        group_id=group_id
    )

    producer = KafkaProducerAdapter(
        bootstrap_servers=bootstrap_servers
    )
    
    detector = EWMADetector()
    
    logger.info(
        f"Starting anomaly service, consuming from {consume_topic}, producing to {produce_topic}"
    )
    
    try:
        for message in consumer.consume():
            try:
                # Message is a dict, expected to match SensorNormalizedEvent
                sensor_id = message.get("sensorId")
                value = message.get("value")
                timestamp_str = message.get("timestamp")
                system = message.get("system")
                
                if not sensor_id or value is None:
                    continue
                    
                with get_db_context() as session:
                    confidence = detector.process_reading(sensor_id, value, db_session=session)
                    
                    if confidence:
                        logger.info(
                            f"Anomaly detected for {sensor_id} with confidence {confidence}"
                        )
                        
                        # Handle timestamp parsing
                        if isinstance(timestamp_str, str):
                            timestamp = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                        else:
                            # Assuming it might be already a datetime object if not serialized, 
                            # but Kafka consumer usually returns dicts from JSON.
                            timestamp = datetime.now() # Fallback or error?
                        
                        # Determine metric - for M1 hardcoded to water_flow for LEAK_SENSOR_01
                        metric = "water_flow" if "LEAK" in sensor_id else "unknown"

                        # Create event
                        event = AnomalyDetectedEvent(
                            timestamp=timestamp,
                            sensorId=sensor_id,
                            system=system,
                            detectionMethod="ewma_drift",
                            confidence=confidence,
                            metric=metric,
                            extra={}
                        )
                        
                        # Write to DB
                        anomaly = Anomaly(
                            timestamp=event.timestamp,
                            sensor_id=event.sensorId,
                            system=event.system,
                            detection_method=event.detectionMethod,
                            confidence=event.confidence,
                            metric=event.metric,
                            extra=event.extra
                        )
                        session.add(anomaly)
                        
                        # Publish event
                        producer.send(produce_topic, event.model_dump(mode='json'))
                    
            except Exception as e:
                logger.error(f"Error processing message: {e}")
                
    except KeyboardInterrupt:
        logger.info("Stopping anomaly service...")
    finally:
        consumer.close()
        producer.close()

if __name__ == "__main__":
    main()
