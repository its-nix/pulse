"""
AI Insight Service - AI-powered insight generation.

Responsibilities:
- Consumes alerts.created events
- Queries database for context (sensor metadata, readings, anomalies)
- Generates insights via templates (M1) or LLM (M5+)
- Persists insights to database
- Publishes insights.generated events

Future: Integration with OpenAI, Anthropic, or local LLM providers
"""

import logging
import os
import uuid
from datetime import datetime
from typing import List

from sqlalchemy import desc

from common.config import get_ai_insight_service_config
from common.db import get_db_context
from common.events import AlertCreatedEvent, InsightGeneratedEvent
from common.kafka import KafkaConsumerAdapter, KafkaProducerAdapter
from common.models import AlertInsight, Anomaly, RawReading
from services.ai_insight.generator import TemplateInsightGenerator

logger = logging.getLogger(__name__)


class InsightService:
    """AI Insight generation service."""

    def __init__(self):
        self.config = get_ai_insight_service_config()

        self.consumer = KafkaConsumerAdapter(
            topic=self.config.kafka_topic_alerts_created,
            bootstrap_servers=self.config.kafka_bootstrap_servers,
            group_id=self.config.kafka_group_id,
        )

        self.producer = KafkaProducerAdapter(
            bootstrap_servers=self.config.kafka_bootstrap_servers
        )

        # Set template directory
        template_dir = self.config.template_dir or os.path.join(
            os.path.dirname(__file__), "templates"
        )
        self.generator = TemplateInsightGenerator(template_dir=template_dir)

    def run(self):
        """Main service loop."""
        logger.info("Starting AI Insight Service")
        logger.info(f"Consuming from: {self.config.kafka_topic_alerts_created}")
        logger.info(f"Publishing to: {self.config.kafka_topic_insights_generated}")
        logger.info(f"Database: {self.config.database_url.split('@')[1]}")

        for message in self.consumer.consume():
            try:
                self.process_message(message)
            except Exception as e:
                logger.error(f"Error processing message: {e}", exc_info=True)

    def process_message(self, message: dict):
        """Process a single alert and generate insight."""
        try:
            alert = AlertCreatedEvent(**message)
        except Exception as e:
            logger.error(f"Invalid message format: {e}")
            return

        logger.info(f"Generating insight for alert {alert.alertId}")

        # Fetch context from single database (now consolidated)
        with get_db_context(self.config) as session:
            # Get recent readings (time-series data)
            readings = self._get_recent_readings(session, alert.sensorId, limit=20)

            # Get recent anomalies
            anomalies = self._get_recent_anomalies(session, alert.sensorId, limit=5)

            # Extract data (avoid DetachedInstanceError)
            readings_data = [
                {
                    "value": r.value,
                    "metadata": r.meta_data,
                    "timestamp": r.timestamp
                }
                for r in readings
            ]

            anomalies_data = [
                {
                    "confidence": a.confidence,
                    "timestamp": a.timestamp,
                    "method": a.detection_method
                }
                for a in anomalies
            ]

            # Generate insight
            generated = self.generator.generate(alert, readings_data, anomalies_data)

            # Persist insight
            insight_db = AlertInsight(
                alert_id=uuid.UUID(alert.alertId),
                summary=generated.summary,
                likely_cause=generated.likely_cause,
                recommended_action=generated.recommended_action,
                severity_rationale=generated.severity_rationale,
                confidence_explanation=generated.confidence_explanation,
                generated_at=datetime.now(),
            )
            session.add(insight_db)
            # Auto-commit on context exit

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
            self.config.kafka_topic_insights_generated,
            event.model_dump(mode="json")
        )

        logger.info(f"Published insight event for alert {alert.alertId}")

    @staticmethod
    def _get_recent_readings(session, sensor_id: str, limit: int = 20) -> List[RawReading]:
        """Fetch recent readings for a sensor."""
        return (
            session.query(RawReading)
            .filter(RawReading.sensor_id == sensor_id)
            .order_by(desc(RawReading.timestamp))
            .limit(limit)
            .all()
        )

    @staticmethod
    def _get_recent_anomalies(session, sensor_id: str, limit: int = 5) -> List[Anomaly]:
        """Fetch recent anomalies for a sensor."""
        return (
            session.query(Anomaly)
            .filter(Anomaly.sensor_id == sensor_id)
            .order_by(desc(Anomaly.timestamp))
            .limit(limit)
            .all()
        )
