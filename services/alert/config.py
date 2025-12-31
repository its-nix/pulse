import os


class Config:
    KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    KAFKA_TOPIC_ANOMALIES = os.getenv("KAFKA_TOPIC_ANOMALIES", "anomalies.detected")
    KAFKA_TOPIC_ALERTS_CREATED = os.getenv("KAFKA_TOPIC_ALERTS_CREATED", "alerts.created")
    KAFKA_TOPIC_ALERTS_UPDATED = os.getenv("KAFKA_TOPIC_ALERTS_UPDATED", "alerts.updated")
    KAFKA_GROUP_ID = os.getenv("KAFKA_GROUP_ID", "alert-service-group")
    DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://postgres:password@localhost:5432/pdm_poc")
