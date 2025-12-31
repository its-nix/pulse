from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class SensorReadingEvent(BaseModel):
    timestamp: datetime
    sensorId: str
    system: str
    value: float
    unit: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AnomalyDetectedEvent(BaseModel):
    timestamp: datetime
    sensorId: str
    system: str
    detectionMethod: str
    confidence: float
    metric: str
    extra: Dict[str, Any] = Field(default_factory=dict)


class AlertCreatedEvent(BaseModel):
    alertId: str
    sensorId: str
    system: str
    floor: Optional[int]
    location: Optional[str]
    severity: str
    priorityScore: float
    message: str
    recommendedAction: str
    status: str
    detectionMethod: str
    timestamp: datetime
    lastUpdatedAt: datetime


class AlertUpdatedEvent(BaseModel):
    alertId: str
    status: str
    lastUpdatedAt: datetime


class InsightGeneratedEvent(BaseModel):
    alertId: str
    sensorId: str
    summary: str
    likelyCause: str
    recommendedAction: str
    severityRationale: str
    confidenceExplanation: str
    generatedAt: datetime
