import os


class Config:
    KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    KAFKA_TOPIC_ALERTS_CREATED = "alerts.created"
    KAFKA_TOPIC_INSIGHTS_GENERATED = "insights.generated"
    KAFKA_GROUP_ID = "ai-insight-service"
    TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "templates")
    
    # Database URLs
    POSTGRES_URL = os.getenv("POSTGRES_URL", "postgresql+psycopg://pdm:pdm@localhost:5432/pdm")
    TIMESCALE_URL = os.getenv("TIMESCALE_URL", "postgresql+psycopg://ts:ts@localhost:5433/ts")
