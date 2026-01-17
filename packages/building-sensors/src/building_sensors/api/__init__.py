"""FastAPI runtime control API.

Provides REST API for:
- Health checks
- Sensor management (CRUD)
- Anomaly injection and control
- Streaming control (start/stop)
- Real-time status monitoring
"""

from building_sensors.api.app import create_app

__all__ = ["create_app"]
