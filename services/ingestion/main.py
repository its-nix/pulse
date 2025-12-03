import logging
import os

from common.db import get_db_context
from common.events import SensorReadingEvent
from common.kafka import KafkaConsumerAdapter
from services.ingestion.models import RawReading

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def main():
    bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    topic = "sensor.readings"
    group_id = "ingestion-service-group"
    
    consumer = KafkaConsumerAdapter(
        topic=topic, 
        bootstrap_servers=bootstrap_servers, 
        group_id=group_id
    )
    
    logger.info(f"Starting ingestion service, consuming from {topic}")
    
    try:
        for message in consumer.consume():
            try:
                # Validate message
                event = SensorReadingEvent(**message)
                
                # Write to DB
                with get_db_context() as session:
                    reading = RawReading(
                        timestamp=event.timestamp,
                        sensor_id=event.sensorId,
                        system=event.system,
                        value=event.value,
                        meta_data=event.metadata
                    )
                    session.add(reading)
                    # Commit happens automatically in get_db_context on exit
                
                logger.info(f"Ingested reading for {event.sensorId} at {event.timestamp}")
                
            except Exception as e:
                logger.error(f"Error processing message: {e}")
                # Continue processing next message
                
    except KeyboardInterrupt:
        logger.info("Stopping ingestion service...")
    finally:
        consumer.close()

if __name__ == "__main__":
    main()
