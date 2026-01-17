"""Pydantic schemas for API request/response models."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from building_sensors.core.types import AnomalyType, BuildingSystem, SensorStatus, SensorType


# Health & Status Schemas
class HealthResponse(BaseModel):
    """Health check response."""

    status: str = Field(default="healthy", description="Health status")
    timestamp: datetime = Field(description="Check timestamp")
    version: str | None = Field(default=None, description="Package version")


class StatusResponse(BaseModel):
    """System status response."""

    building_name: str
    building_id: str
    sensor_count: int
    systems: dict[str, int]
    floor_counts: dict[int, int]
    zone_counts: dict[str, int] | None = None
    active_anomalies: int
    is_streaming: bool
    stream_interval: float
    streaming_adapter_count: int


# Sensor Schemas
class SensorResponse(BaseModel):
    """Sensor details response."""

    sensor_id: str
    system: str
    sensor_type: str
    floor: int | None
    zone: str | None
    location: str | None
    unit: str
    status: str
    current_value: float | None = None
    last_update: datetime | None = None
    pattern_count: int = 0
    has_active_anomaly: bool = False


class SensorListResponse(BaseModel):
    """List of sensors response."""

    sensors: list[SensorResponse]
    total: int
    page: int = 1
    page_size: int = 100


class SensorCreateRequest(BaseModel):
    """Create sensor request."""

    sensor_id: str = Field(description="Unique sensor identifier")
    system: BuildingSystem = Field(description="Building system")
    sensor_type: SensorType = Field(description="Sensor type")
    floor: int | None = Field(default=None, description="Floor number")
    zone: str | None = Field(default=None, description="Zone identifier")
    location: str | None = Field(default=None, description="Location description")


# Anomaly Schemas
class AnomalyTriggerRequest(BaseModel):
    """Trigger anomaly request."""

    sensor_ids: list[str] = Field(description="Sensor IDs to affect")
    anomaly_type: AnomalyType = Field(description="Type of anomaly")
    duration_seconds: float | None = Field(
        default=None, description="Duration in seconds (None = indefinite)"
    )
    config: dict[str, Any] = Field(
        default_factory=dict, description="Anomaly-specific configuration"
    )


class AnomalyResponse(BaseModel):
    """Anomaly details response."""

    anomaly_id: str
    anomaly_type: str
    sensor_ids: list[str]
    is_active: bool
    status: str | None = None
    activated_at: datetime | None = None
    duration_seconds: float | None = None
    config: dict[str, Any]
    scenario_name: str | None = None


class AnomalyListResponse(BaseModel):
    """List of active anomalies response."""

    anomalies: list[AnomalyResponse]
    total: int
    count: int | None = None


class ScenarioResponse(BaseModel):
    """Anomaly scenario response."""

    name: str
    description: str
    system: str
    anomaly_type: str
    sensor_pattern: str
    default_config: dict[str, Any]


class ScenarioListResponse(BaseModel):
    """List of available scenarios."""

    scenarios: list[ScenarioResponse]
    total: int
    count: int | None = None


class ScenarioTriggerRequest(BaseModel):
    """Trigger scenario request."""

    config_override: dict[str, Any] = Field(
        default_factory=dict, description="Override scenario default config"
    )


# Streaming Schemas
class StreamingStatusResponse(BaseModel):
    """Streaming status response."""

    is_streaming: bool
    interval_seconds: float
    adapter_count: int
    adapters: list[dict[str, Any]]


class StreamingStartRequest(BaseModel):
    """Start streaming request."""

    interval_seconds: float | None = Field(
        default=None, description="Override interval (None = use current)"
    )


class StreamingStopRequest(BaseModel):
    """Stop streaming request."""

    pass


# Reading Schemas
class ReadingResponse(BaseModel):
    """Sensor reading response."""

    sensor_id: str
    value: float
    timestamp: datetime
    system: str
    floor: int | None
    zone: str | None
    location: str | None
    unit: str
    metadata: dict[str, Any]


class ReadingsGenerateRequest(BaseModel):
    """Generate readings request."""

    sensor_ids: list[str] | None = Field(
        default=None, description="Specific sensor IDs (None = all)"
    )
    timestamp: datetime | None = Field(default=None, description="Timestamp to use")


class ReadingsResponse(BaseModel):
    """Readings response."""

    readings: list[ReadingResponse]
    sensor_count: int | None = None
    total: int
    timestamp: datetime


# Error Schemas
class ErrorResponse(BaseModel):
    """Error response."""

    error: str = Field(description="Error type")
    message: str = Field(description="Error message")
    detail: str | None = Field(default=None, description="Additional details")
