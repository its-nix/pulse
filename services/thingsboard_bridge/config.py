import os


class Config:
    KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    KAFKA_TOPIC_SENSOR_NORMALIZED = os.getenv("KAFKA_TOPIC_SENSOR_NORMALIZED", "sensor.normalized")
    KAFKA_TOPIC_ALERTS_CREATED = os.getenv("KAFKA_TOPIC_ALERTS_CREATED", "alerts.created")
    KAFKA_TOPIC_ALERTS_UPDATED = os.getenv("KAFKA_TOPIC_ALERTS_UPDATED", "alerts.updated")
    KAFKA_TOPIC_INSIGHTS_GENERATED = os.getenv(
        "KAFKA_TOPIC_INSIGHTS_GENERATED", "insights.generated"
    )
    KAFKA_GROUP_ID = os.getenv("KAFKA_GROUP_ID", "thingsboard-bridge-group")

    THINGSBOARD_URL = os.getenv("THINGSBOARD_URL", "http://localhost:9090")
    THINGSBOARD_USERNAME = os.getenv("THINGSBOARD_USERNAME", "tenant@thingsboard.org")
    THINGSBOARD_PASSWORD = os.getenv("THINGSBOARD_PASSWORD", "tenant")

    DATABASE_URL = os.getenv(
        "DATABASE_URL", "postgresql+psycopg://postgres:password@localhost:5432/pdm_poc"
    )
