"""Pydantic Settings for building sensors configuration."""

from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class SensorSettings(BaseSettings):
    """Sensor generation settings."""

    model_config = SettingsConfigDict(
        env_prefix="SENSOR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    default_noise_std: float = Field(
        default=1.0,
        description="Default noise standard deviation for sensors",
    )
    enable_patterns: bool = Field(
        default=True,
        description="Enable temporal patterns (time-of-day, seasonal, etc.)",
    )
    enable_anomalies: bool = Field(
        default=False,
        description="Enable anomaly injection by default",
    )
    random_seed: int | None = Field(
        default=None,
        description="Random seed for reproducibility (None = random)",
    )


class StreamingSettings(BaseSettings):
    """Streaming settings."""

    model_config = SettingsConfigDict(
        env_prefix="STREAMING_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    interval_seconds: float = Field(
        default=60.0,
        description="Streaming interval in seconds",
        gt=0,
    )
    batch_size: int = Field(
        default=1000,
        description="Batch size for streaming",
        gt=0,
    )
    enabled: bool = Field(
        default=False,
        description="Enable streaming on startup",
    )


class KafkaSettings(BaseSettings):
    """Kafka streaming settings."""

    model_config = SettingsConfigDict(
        env_prefix="KAFKA_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bootstrap_servers: str = Field(
        default="localhost:9092",
        description="Kafka bootstrap servers",
    )
    topic: str = Field(
        default="building.sensors",
        description="Kafka topic for sensor data",
    )
    client_id: str = Field(
        default="building-sensors",
        description="Kafka client ID",
    )
    compression_type: str | None = Field(
        default="gzip",
        description="Compression type (gzip, snappy, lz4, zstd, or None)",
    )
    acks: str = Field(
        default="all",
        description="Acknowledgment level (0, 1, or all)",
    )
    retries: int = Field(
        default=3,
        description="Number of retries on failure",
        ge=0,
    )
    additional_config: dict[str, Any] = Field(
        default_factory=dict,
        description="Additional Kafka producer configuration",
    )

    def to_producer_config(self) -> dict[str, Any]:
        """Convert to Kafka producer configuration dict.

        Returns:
            Kafka producer configuration.
        """
        config = {
            "bootstrap.servers": self.bootstrap_servers,
            "client.id": self.client_id,
            "acks": self.acks,
            "retries": self.retries,
        }

        if self.compression_type:
            config["compression.type"] = self.compression_type

        # Add any additional config
        config.update(self.additional_config)

        return config


class MQTTSettings(BaseSettings):
    """MQTT streaming settings."""

    model_config = SettingsConfigDict(
        env_prefix="MQTT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    broker_host: str = Field(
        default="localhost",
        description="MQTT broker hostname or IP",
    )
    broker_port: int = Field(
        default=1883,
        description="MQTT broker port",
        gt=0,
        lt=65536,
    )
    topic_prefix: str = Field(
        default="building/sensors",
        description="MQTT topic prefix",
    )
    qos: int = Field(
        default=1,
        description="Quality of Service level (0, 1, or 2)",
        ge=0,
        le=2,
    )
    client_id: str = Field(
        default="building-sensors",
        description="MQTT client ID",
    )
    username: str | None = Field(
        default=None,
        description="MQTT username for authentication",
    )
    password: str | None = Field(
        default=None,
        description="MQTT password for authentication",
    )
    keepalive: int = Field(
        default=60,
        description="Keepalive interval in seconds",
        gt=0,
    )


class APISettings(BaseSettings):
    """FastAPI settings."""

    model_config = SettingsConfigDict(
        env_prefix="API_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = Field(
        default="0.0.0.0",
        description="API host to bind to",
    )
    port: int = Field(
        default=8000,
        description="API port to bind to",
        gt=0,
        lt=65536,
    )
    reload: bool = Field(
        default=False,
        description="Enable auto-reload in development",
    )
    log_level: str = Field(
        default="info",
        description="Logging level (debug, info, warning, error)",
    )
    cors_enabled: bool = Field(
        default=True,
        description="Enable CORS",
    )
    cors_origins: list[str] = Field(
        default_factory=lambda: ["*"],
        description="Allowed CORS origins",
    )
