import logging
import threading
import time
from typing import Dict, Optional

from sqlalchemy import text

from common.db import get_db_context
from common.events import (
    AlertCreatedEvent,
    AlertUpdatedEvent,
    InsightGeneratedEvent,
    SensorReadingEvent,
)
from common.kafka import KafkaConsumerAdapter
from services.thingsboard_bridge.client import ThingsBoardClient
from services.thingsboard_bridge.config import Config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

tb_client = ThingsBoardClient()


def get_sensor_metadata(sensor_id: str) -> Optional[Dict]:
    with get_db_context() as session:
        result = session.execute(
            text("SELECT system, floor, location FROM sensors WHERE sensor_id = :sensor_id"),
            {"sensor_id": sensor_id},
        ).fetchone()

        if result:
            return {"system": result[0], "floor": result[1], "location": result[2]}
    return None


def get_alert_details(alert_id: str) -> Optional[Dict]:
    with get_db_context() as session:
        result = session.execute(
            text(
                "SELECT sensor_id, detection_method, severity "
                "FROM alerts WHERE alert_id = :alert_id"
            ),
            {"alert_id": alert_id},
        ).fetchone()

        if result:
            return {
                "sensor_id": result[0],
                "detection_method": result[1],
                "severity": result[2],
            }
    return None


def process_telemetry():
    consumer = KafkaConsumerAdapter(
        topic=Config.KAFKA_TOPIC_SENSOR_NORMALIZED,
        bootstrap_servers=Config.KAFKA_BOOTSTRAP_SERVERS,
        group_id=Config.KAFKA_GROUP_ID,
    )

    logger.info("Starting telemetry consumer...")

    for message in consumer.consume():
        try:
            event = SensorReadingEvent(**message)

            # Ensure device exists (with caching in client)
            # If not in cache, we need metadata to create it properly
            if event.sensorId not in tb_client.device_token_cache:
                metadata = get_sensor_metadata(event.sensorId)
                if metadata:
                    tb_client.get_or_create_device(
                        event.sensorId, metadata["system"], metadata["floor"], metadata["location"]
                    )
                else:
                    logger.warning(f"Unknown sensor {event.sensorId}, cannot create device.")
                    continue

            # Post telemetry
            tb_client.post_telemetry(
                event.sensorId, int(event.timestamp.timestamp() * 1000), event.value
            )

        except Exception as e:
            logger.error(f"Error processing telemetry: {e}")


def process_alerts():
    consumer = KafkaConsumerAdapter(
        topic=Config.KAFKA_TOPIC_ALERTS_CREATED,
        bootstrap_servers=Config.KAFKA_BOOTSTRAP_SERVERS,
        group_id=Config.KAFKA_GROUP_ID + "-alerts",  # Different group or same?
        # If same group, partitions are split. We want both consumers to run in this process.
        # Actually, if we use the same group ID for different topics in the same process,
        # it's tricky with the Adapter if it doesn't support subscription to multiple topics.
        # The Adapter takes a single topic.
        # So we should use different group IDs or just different consumer instances.
        # If we use the same group ID for two consumers in the same process subscribing
        # to different topics, it *might* work if they are treated as members of the group.
        # But usually, for different functionalities, different groups are safer to avoid
        # rebalance issues if one lags.
        # However, we want to consume ALL alerts and ALL telemetry.
        # Let's use a suffix for alerts to be safe.
    )

    logger.info("Starting alerts consumer...")

    for message in consumer.consume():
        try:
            event = AlertCreatedEvent(**message)

            # Map severity
            tb_severity = "WARNING"
            if event.priorityScore >= 0.8:
                tb_severity = "CRITICAL"
            elif event.priorityScore >= 0.6:
                tb_severity = "MAJOR"
            elif event.priorityScore >= 0.4:
                tb_severity = "MINOR"

            # Map status
            tb_status = "ACTIVE_UNACK"
            if event.status == "ACKNOWLEDGED":
                tb_status = "ACTIVE_ACK"
            elif event.status == "RESOLVED":
                tb_status = "CLEARED_ACK"

            # Create Alarm
            tb_client.create_alarm(
                sensor_id=event.sensorId,
                alarm_type=event.detectionMethod.upper(),  # e.g. EWMA_DRIFT
                severity=tb_severity,
                status=tb_status,
                details={
                    "message": event.message,
                    "recommendedAction": event.recommendedAction,
                    "alertId": event.alertId,
                    "priorityScore": event.priorityScore,
                },
            )

            # Note: AI Insights sync is separate (T3), but we can do it here if we have the data.
            # The AlertCreatedEvent doesn't have the insights yet (they are generated by
            # ai-insight-service AFTER alert is created).
            # So we might need to listen to another topic or query DB.
            # Task T3 says "Sync AI insight attributes".
            # Since ai-insight-service writes to DB, we might need to poll or listen
            # to an update event. But currently there is no "insights.generated" event.
            # We can query the DB for insights when we process the alert, but they
            # might not be there yet. Or we can wait for T3 implementation.

        except Exception as e:
            logger.error(f"Error processing alert: {e}")


def process_insights():
    consumer = KafkaConsumerAdapter(
        topic=Config.KAFKA_TOPIC_INSIGHTS_GENERATED,
        bootstrap_servers=Config.KAFKA_BOOTSTRAP_SERVERS,
        group_id=Config.KAFKA_GROUP_ID + "-insights",
    )

    logger.info("Starting insights consumer...")

    for message in consumer.consume():
        try:
            event = InsightGeneratedEvent(**message)

            attributes = {
                "ai_summary": event.summary,
                "ai_likely_cause": event.likelyCause,
                "ai_recommended_action": event.recommendedAction,
                "ai_severity_rationale": event.severityRationale,
                "ai_confidence_explanation": event.confidenceExplanation,
            }

            tb_client.save_device_attributes_by_name(event.sensorId, attributes)
            logger.info(f"Synced AI insights for sensor {event.sensorId}")

        except Exception as e:
            logger.error(f"Error processing insight: {e}")


def process_alert_updates():
    consumer = KafkaConsumerAdapter(
        topic=Config.KAFKA_TOPIC_ALERTS_UPDATED,
        bootstrap_servers=Config.KAFKA_BOOTSTRAP_SERVERS,
        group_id=Config.KAFKA_GROUP_ID + "-alert-updates",
    )

    logger.info("Starting alert updates consumer...")

    for message in consumer.consume():
        try:
            event = AlertUpdatedEvent(**message)

            alert_details = get_alert_details(event.alertId)
            if not alert_details:
                logger.warning(f"Alert {event.alertId} not found in DB, skipping update.")
                continue

            # Map status
            tb_status = "ACTIVE_UNACK"
            if event.status == "ACKNOWLEDGED":
                tb_status = "ACTIVE_ACK"
            elif event.status == "RESOLVED":
                tb_status = "CLEARED_ACK"

            # Map severity
            tb_severity = alert_details["severity"]
            if tb_severity == "HIGH":
                tb_severity = "CRITICAL"
            elif tb_severity == "MEDIUM":
                tb_severity = "MAJOR"
            elif tb_severity == "LOW":
                tb_severity = "MINOR"
            else:
                tb_severity = "WARNING"

            tb_client.create_alarm(
                sensor_id=alert_details["sensor_id"],
                alarm_type=alert_details["detection_method"].upper(),
                severity=tb_severity,
                status=tb_status,
                details={"alertId": event.alertId, "status": event.status},
            )
            logger.info(f"Updated alarm status for alert {event.alertId} to {tb_status}")

        except Exception as e:
            logger.error(f"Error processing alert update: {e}")


def main():
    # Start threads
    t1 = threading.Thread(target=process_telemetry, daemon=True)
    t2 = threading.Thread(target=process_alerts, daemon=True)
    t3 = threading.Thread(target=process_insights, daemon=True)
    t4 = threading.Thread(target=process_alert_updates, daemon=True)

    t1.start()
    t2.start()
    t3.start()
    t4.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Stopping thingsboard-bridge...")


if __name__ == "__main__":
    main()
