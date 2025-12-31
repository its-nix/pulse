import logging
import uuid

from common.db import get_db_context
from common.events import AlertCreatedEvent, AnomalyDetectedEvent
from common.kafka import KafkaConsumerAdapter, KafkaProducerAdapter
from services.alert.config import Config
from services.alert.models import Alert, Sensor

logger = logging.getLogger(__name__)

class AlertService:
    def __init__(self):
        self.consumer = KafkaConsumerAdapter(
            topic=Config.KAFKA_TOPIC_ANOMALIES,
            bootstrap_servers=Config.KAFKA_BOOTSTRAP_SERVERS,
            group_id=Config.KAFKA_GROUP_ID,
        )
        self.producer = KafkaProducerAdapter(
            bootstrap_servers=Config.KAFKA_BOOTSTRAP_SERVERS
        )

    def run(self):
        logger.info("Starting Alert Service...")
        for message in self.consumer.consume():
            try:
                self.process_message(message)
            except Exception as e:
                logger.error(f"Error processing message: {e}", exc_info=True)

    def process_message(self, message: dict):
        try:
            anomaly = AnomalyDetectedEvent(**message)
        except Exception as e:
            logger.error(f"Invalid message format: {e}")
            return

        if anomaly.confidence < 0.8:
            logger.info(f"Ignoring anomaly with low confidence: {anomaly.confidence}")
            return

        with get_db_context() as session:
            sensor = session.query(Sensor).filter(Sensor.sensor_id == anomaly.sensorId).first()
            
            floor = sensor.floor if sensor else None
            location = sensor.location if sensor else "Unknown"
            
            alert_uuid = uuid.uuid4()
            alert_id_str = str(alert_uuid)
            severity = "HIGH"
            priority_score = anomaly.confidence
            message_text = "Possible slow water leak (flow above normal baseline)."
            recommended_action = "Inspect leak zone and close valve if leak is confirmed."
            status = "NEW"
            
            alert = Alert(
                alert_id=alert_uuid,
                sensor_id=anomaly.sensorId,
                system=anomaly.system,
                floor=floor,
                location=location,
                severity=severity,
                priority_score=priority_score,
                message=message_text,
                recommended_action=recommended_action,
                status=status,
                detection_method=anomaly.detectionMethod,
                timestamp=anomaly.timestamp,
                last_updated=anomaly.timestamp
            )
            
            session.add(alert)
            # Commit is handled by context manager
            
            alert_event = AlertCreatedEvent(
                alertId=alert_id_str,
                sensorId=anomaly.sensorId,
                system=anomaly.system,
                floor=floor,
                location=location,
                severity=severity,
                priorityScore=priority_score,
                message=message_text,
                recommendedAction=recommended_action,
                status=status,
                detectionMethod=anomaly.detectionMethod,
                timestamp=anomaly.timestamp,
                lastUpdatedAt=anomaly.timestamp
            )
            
            self.producer.send(
                Config.KAFKA_TOPIC_ALERTS_CREATED, alert_event.model_dump(mode="json")
            )
            logger.info(f"Created alert {alert_id_str} for sensor {anomaly.sensorId}")
