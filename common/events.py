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
