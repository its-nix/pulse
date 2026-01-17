"""Sensors management router."""

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from building_sensors.api.dependencies import OrchestratorDep
from building_sensors.api.schemas import (
    ReadingResponse,
    ReadingsGenerateRequest,
    ReadingsResponse,
    SensorCreateRequest,
    SensorListResponse,
    SensorResponse,
)
from building_sensors.core.types import BuildingSystem

router = APIRouter(prefix="/api/v1/sensors", tags=["sensors"])


def _sensor_to_response(sensor: Any) -> SensorResponse:
    """Convert sensor to response model.

    Args:
        sensor: BaseSensor instance.

    Returns:
        SensorResponse model.
    """
    return SensorResponse(
        sensor_id=sensor.config.sensor_id,
        system=sensor.config.system.value,
        sensor_type=sensor.config.sensor_type.value,
        floor=sensor.config.floor,
        zone=sensor.config.zone,
        location=sensor.config.location,
        unit=sensor.config.unit,
        status=sensor.status,
        current_value=sensor.last_value,
        last_update=sensor.last_update,
        pattern_count=len(sensor.patterns),
        has_active_anomaly=sensor.has_active_anomaly(),
    )


@router.get("", response_model=SensorListResponse)
async def list_sensors(
    orchestrator: OrchestratorDep,
    system: BuildingSystem | None = Query(default=None, description="Filter by system"),
    floor: int | None = Query(default=None, description="Filter by floor"),
    zone: str | None = Query(default=None, description="Filter by zone"),
    page: int = Query(default=1, ge=1, description="Page number"),
    page_size: int = Query(default=100, ge=1, le=1000, description="Page size"),
) -> SensorListResponse:
    """List all sensors with optional filters.

    Args:
        orchestrator: Orchestrator dependency.
        system: Optional system filter.
        floor: Optional floor filter.
        zone: Optional zone filter.
        page: Page number (1-indexed).
        page_size: Number of sensors per page.

    Returns:
        Paginated list of sensors.
    """
    # Get filtered sensors
    if system:
        sensors = orchestrator.get_sensors_by_system(system)
    elif floor is not None:
        sensors = orchestrator.get_sensors_by_floor(floor)
    elif zone:
        sensors = orchestrator.get_sensors_by_zone(zone)
    else:
        # Get all sensors from batch generator
        sensors = orchestrator._batch_generator._sensors

    # Apply pagination
    total = len(sensors)
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    page_sensors = sensors[start_idx:end_idx]

    # Convert to response models
    sensor_responses = [_sensor_to_response(s) for s in page_sensors]

    return SensorListResponse(
        sensors=sensor_responses,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{sensor_id}", response_model=SensorResponse)
async def get_sensor(
    sensor_id: str,
    orchestrator: OrchestratorDep,
) -> SensorResponse:
    """Get sensor by ID.

    Args:
        sensor_id: Sensor identifier.
        orchestrator: Orchestrator dependency.

    Returns:
        Sensor details.

    Raises:
        HTTPException: If sensor not found.
    """
    sensor = orchestrator.get_sensor(sensor_id)
    if sensor is None:
        raise HTTPException(status_code=404, detail=f"Sensor not found: {sensor_id}")

    return _sensor_to_response(sensor)


@router.post("", response_model=SensorResponse, status_code=200)
async def create_sensor(
    request: SensorCreateRequest,
    orchestrator: OrchestratorDep,
) -> SensorResponse:
    """Create a new sensor at runtime.

    Args:
        request: Sensor creation request.
        orchestrator: Orchestrator dependency.

    Returns:
        Created sensor details.

    Raises:
        HTTPException: If sensor already exists or creation fails.
    """
    # Check if sensor already exists
    existing = orchestrator.get_sensor(request.sensor_id)
    if existing is not None:
        raise HTTPException(
            status_code=409, detail=f"Sensor already exists: {request.sensor_id}"
        )

    try:
        # Create sensor based on system type
        # Import factory functions dynamically based on system
        from building_sensors.models.systems.electrical import create_electrical_sensor
        from building_sensors.models.systems.elevators import create_elevator_sensor
        from building_sensors.models.systems.environmental import create_environmental_sensor
        from building_sensors.models.systems.fire_safety import create_fire_safety_sensor
        from building_sensors.models.systems.hvac import create_hvac_sensor
        from building_sensors.models.systems.lighting import create_lighting_sensor
        from building_sensors.models.systems.other import create_other_sensor
        from building_sensors.models.systems.parking import create_parking_sensor
        from building_sensors.models.systems.plumbing import create_plumbing_sensor
        from building_sensors.models.systems.security import create_security_sensor
        from building_sensors.models.systems.smart_rooms import create_smart_room_sensor

        factory_map = {
            BuildingSystem.ELECTRICAL: create_electrical_sensor,
            BuildingSystem.HVAC: create_hvac_sensor,
            BuildingSystem.PLUMBING: create_plumbing_sensor,
            BuildingSystem.FIRE_SAFETY: create_fire_safety_sensor,
            BuildingSystem.LIGHTING: create_lighting_sensor,
            BuildingSystem.SECURITY: create_security_sensor,
            BuildingSystem.ELEVATORS: create_elevator_sensor,
            BuildingSystem.ENVIRONMENTAL: create_environmental_sensor,
            BuildingSystem.SMART_ROOMS: create_smart_room_sensor,
            BuildingSystem.PARKING: create_parking_sensor,
            BuildingSystem.OTHER: create_other_sensor,
        }

        factory = factory_map.get(request.system)
        if factory is None:
            raise HTTPException(status_code=400, detail=f"Invalid system: {request.system}")

        sensor = factory(
            sensor_id=request.sensor_id,
            sensor_type=request.sensor_type,
            floor=request.floor,
            zone=request.zone,
            location=request.location,
        )

        orchestrator.add_sensor(sensor)
        return _sensor_to_response(sensor)

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create sensor: {str(e)}")


@router.delete("/{sensor_id}", status_code=200)
async def delete_sensor(
    sensor_id: str,
    orchestrator: OrchestratorDep,
) -> dict[str, str]:
    """Delete a sensor.

    Args:
        sensor_id: Sensor identifier.
        orchestrator: Orchestrator dependency.

    Returns:
        Deletion confirmation with status.

    Raises:
        HTTPException: If sensor not found.
    """
    removed = orchestrator.remove_sensor(sensor_id)
    if not removed:
        raise HTTPException(status_code=404, detail=f"Sensor not found: {sensor_id}")

    return {
        "sensor_id": sensor_id,
        "status": "deleted"
    }


@router.post("/generate", response_model=ReadingsResponse)
async def generate_readings(
    orchestrator: OrchestratorDep,
    system: BuildingSystem | None = Query(default=None, description="Filter by system"),
    request: ReadingsGenerateRequest = ReadingsGenerateRequest(),
) -> ReadingsResponse:
    """Generate readings for sensors.

    Args:
        orchestrator: Orchestrator dependency.
        system: Optional system filter.
        request: Generate request (optional).

    Returns:
        Generated readings.
    """
    timestamp = request.timestamp or datetime.now(timezone.utc)

    if request.sensor_ids:
        # Generate for specific sensors
        readings = []
        for sensor_id in request.sensor_ids:
            sensor = orchestrator.get_sensor(sensor_id)
            if sensor:
                value = sensor.read_value(timestamp)
                reading = sensor.create_reading(value, timestamp)
                readings.append(reading)
    elif system:
        # Generate for specific system
        readings = orchestrator.generate_by_system(system, timestamp)
    else:
        # Generate for all sensors
        readings = orchestrator.generate_readings(timestamp)

    # Convert to response models
    reading_responses = [
        ReadingResponse(
            sensor_id=r.sensor_id,
            value=r.value,
            timestamp=r.timestamp,
            system=r.system.value,
            floor=r.floor,
            zone=r.zone,
            location=r.location,
            unit=r.unit,
            metadata=r.metadata,
        )
        for r in readings
    ]

    return ReadingsResponse(
        readings=reading_responses,
        sensor_count=len(reading_responses),
        total=len(reading_responses),
        timestamp=timestamp,
    )
