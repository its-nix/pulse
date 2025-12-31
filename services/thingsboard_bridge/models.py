from typing import Any, Dict

from pydantic import BaseModel


class ThingsBoardTelemetry(BaseModel):
    ts: int  # timestamp in milliseconds
    values: Dict[str, Any]


class ThingsBoardAlarm(BaseModel):
    type: str
    severity: str
    status: str
    details: Dict[str, Any]
