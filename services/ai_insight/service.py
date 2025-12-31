import logging
import uuid
from datetime import datetime

from common.events import AlertCreatedEvent, InsightGeneratedEvent
from common.kafka import KafkaConsumerAdapter, KafkaProducerAdapter
from services.ai_insight.config import Config
from services.ai_insight.db import (
    get_postgres_context,
    get_recent_anomalies,
    get_recent_readings,
    get_timescale_context,
    save_insight,
)
from services.ai_insight.generator import TemplateInsightGenerator
from services.ai_insight.models import AlertInsight

logger = logging.getLogger(__name__)


class InsightService:
    def __init__(self):
        self.consumer = KafkaConsumerAdapter(
            topic=Config.KAFKA_TOPIC_ALERTS_CREATED,
            bootstrap_servers=Config.KAFKA_BOOTSTRAP_SERVERS,
            group_id=Config.KAFKA_GROUP_ID,
        )
        self.producer = KafkaProducerAdapter(
            bootstrap_servers=Config.KAFKA_BOOTSTRAP_SERVERS
        )
        self.generator = TemplateInsightGenerator(template_dir=Config.TEMPLATE_DIR)

    def run(self):
        logger.info("Starting AI Insight Service...")
        for message in self.consumer.consume():
            try:
                self.process_message(message)
            except Exception as e:
                logger.error(f"Error processing message: {e}", exc_info=True)

    def process_message(self, message: dict):
        try:
            alert = AlertCreatedEvent(**message)
        except Exception as e:
            logger.error(f"Invalid message format: {e}")
            return

        logger.info(f"Generating insight for alert {alert.alertId}")

        # Fetch context from TimescaleDB and extract data while session is active
        with get_timescale_context() as ts_session:
            readings = get_recent_readings(ts_session, alert.sensorId)
            anomalies = get_recent_anomalies(ts_session, alert.sensorId)
            
            # Extract values while session is active to avoid DetachedInstanceError
            readings_data = [
                {"value": r.value, "metadata": r.metadata_, "timestamp": r.timestamp}
                for r in readings
            ]
            anomalies_data = [
                {"confidence": a.confidence, "timestamp": a.timestamp}
                for a in anomalies
            ]

        # Generate insight using extracted data
        generated = self.generator.generate(alert, readings_data, anomalies_data)

        # Persist insight to Postgres
        with get_postgres_context() as pg_session:
            insight_db = AlertInsight(
                alert_id=uuid.UUID(alert.alertId),
                summary=generated.summary,
                likely_cause=generated.likely_cause,
                recommended_action=generated.recommended_action,
                severity_rationale=generated.severity_rationale,
                confidence_explanation=generated.confidence_explanation,
                generated_at=datetime.now(),
            )
            
            save_insight(pg_session, insight_db)
            logger.info(f"Insight saved for alert {alert.alertId}")

            # Publish event
            event = InsightGeneratedEvent(
                alertId=alert.alertId,
                sensorId=alert.sensorId,
                summary=generated.summary,
                likelyCause=generated.likely_cause,
                recommendedAction=generated.recommended_action,
                severityRationale=generated.severity_rationale,
                confidenceExplanation=generated.confidence_explanation,
                generatedAt=insight_db.generated_at,
            )
            self.producer.send(
                Config.KAFKA_TOPIC_INSIGHTS_GENERATED, event.model_dump(mode="json")
            )
            logger.info(f"Published insight event for alert {alert.alertId}")
