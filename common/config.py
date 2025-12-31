"""
Unified configuration module for all PdM PoC services.

Uses Pydantic Settings for type-safe configuration with environment variable support.
All services should import from this module rather than defining their own config classes.
"""

import os
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class ServiceConfig(BaseSettings):
    """
    Shared configuration for all PdM PoC services.

    Environment variables take precedence over defaults.
    Use .env file for local development.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # === Kafka Configuration ===
    kafka_bootstrap_servers: str = "localhost:9092"

    # Kafka Topics
    kafka_topic_sensor_readings: str = "sensor.readings"
    kafka_topic_sensor_normalized: str = "sensor.normalized"  # DEPRECATED - will be removed
    kafka_topic_anomalies_detected: str = "anomalies.detected"
    kafka_topic_alerts_created: str = "alerts.created"
    kafka_topic_alerts_updated: str = "alerts.updated"
    kafka_topic_insights_generated: str = "insights.generated"

    # Service-specific Kafka group IDs (override in service)
    kafka_group_id: str = "pdm-service-group"

    # === Database Configuration ===
    # After consolidation, this will be the single DB URL for both Postgres + TimescaleDB
    database_url: str = "postgresql+psycopg://pdm:pdm123@postgres:5432/pdm"

    # DEPRECATED: Dual-DB URLs (to be removed after Sprint 2)
    postgres_url: Optional[str] = None  # Legacy for ai_insight service
    timescale_url: Optional[str] = None  # Legacy for ai_insight service

    # === ThingsBoard Configuration ===
    thingsboard_url: str = "http://localhost:9090"
    thingsboard_username: str = "tenant@thingsboard.org"
    thingsboard_password: str = "tenant"

    # === Service-Specific Configuration ===
    # These can be overridden by individual services if needed

    # AI Insight Service
    template_dir: Optional[str] = None  # Will be set by ai_insight service

    # Logging
    log_level: str = "INFO"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        # Backward compatibility: populate dual-DB URLs if not set
        # This will be removed in Sprint 2 after DB consolidation
        if self.postgres_url is None:
            self.postgres_url = self.database_url
        if self.timescale_url is None:
            self.timescale_url = self.database_url


# Singleton instance for import convenience
config = ServiceConfig()


def get_config() -> ServiceConfig:
    """
    Get the global config instance.

    Useful for dependency injection patterns.
    """
    return config


# Service-specific config factory functions
def get_alert_service_config() -> ServiceConfig:
    """Alert service configuration with specific defaults."""
    return ServiceConfig(kafka_group_id="alert-service-group")


def get_ai_insight_service_config() -> ServiceConfig:
    """AI Insight service configuration with specific defaults."""
    cfg = ServiceConfig(kafka_group_id="ai-insight-service")
    # Set template directory relative to ai_insight service
    if cfg.template_dir is None:
        cfg.template_dir = os.path.join(
            os.path.dirname(__file__), "..", "services", "ai_insight", "templates"
        )
    return cfg


def get_anomaly_service_config() -> ServiceConfig:
    """Anomaly service configuration with specific defaults."""
    return ServiceConfig(kafka_group_id="anomaly-service-group")


def get_ingestion_service_config() -> ServiceConfig:
    """Ingestion service configuration with specific defaults."""
    return ServiceConfig(kafka_group_id="ingestion-service-group")


def get_thingsboard_bridge_config() -> ServiceConfig:
    """ThingsBoard bridge configuration with specific defaults."""
    return ServiceConfig(kafka_group_id="thingsboard-bridge-group")
