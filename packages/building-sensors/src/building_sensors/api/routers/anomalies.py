"""Anomalies management router."""

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException

from building_sensors.anomalies.scenarios import SCENARIOS as ANOMALY_SCENARIOS
from building_sensors.anomalies.types import (
    DriftAnomaly,
    DropoutAnomaly,
    NoiseIncreaseAnomaly,
    OffsetAnomaly,
    OscillationAnomaly,
    SpikeAnomaly,
    StuckAnomaly,
)
from building_sensors.api.dependencies import OrchestratorDep
from building_sensors.api.schemas import (
    AnomalyListResponse,
    AnomalyResponse,
    AnomalyTriggerRequest,
    ScenarioListResponse,
    ScenarioResponse,
    ScenarioTriggerRequest,
)
from building_sensors.core.types import AnomalyType

router = APIRouter(prefix="/api/v1/anomalies", tags=["anomalies"])

# Track active anomalies globally
_active_anomalies: dict[str, dict[str, Any]] = {}


def _create_anomaly_from_request(
    anomaly_type: AnomalyType, config: dict[str, Any]
) -> Any:
    """Create anomaly instance from request.

    Args:
        anomaly_type: Type of anomaly.
        config: Anomaly configuration.

    Returns:
        AnomalyInjector instance.

    Raises:
        ValueError: If unknown anomaly type.
    """
    from building_sensors.anomalies.base import AnomalyConfig
    from building_sensors.anomalies.types import (
        DriftAnomalyConfig,
        DropoutAnomalyConfig,
        NoiseIncreaseAnomalyConfig,
        OffsetAnomalyConfig,
        OscillationAnomalyConfig,
        SpikeAnomalyConfig,
        StuckAnomalyConfig,
    )

    # Normalize field names (handle both "direction" and "spike_direction" formats)
    normalized_config = config.copy()
    if "direction" in normalized_config and anomaly_type == AnomalyType.SPIKE:
        normalized_config["spike_direction"] = normalized_config.pop("direction")
    if "direction" in normalized_config and anomaly_type == AnomalyType.DRIFT:
        normalized_config["drift_direction"] = normalized_config.pop("direction")

    if anomaly_type == AnomalyType.SPIKE:
        anomaly_config = SpikeAnomalyConfig(**normalized_config)
        return SpikeAnomaly(config=anomaly_config)
    elif anomaly_type == AnomalyType.DRIFT:
        anomaly_config = DriftAnomalyConfig(**normalized_config)
        return DriftAnomaly(config=anomaly_config)
    elif anomaly_type == AnomalyType.DROPOUT:
        anomaly_config = DropoutAnomalyConfig(**normalized_config)
        return DropoutAnomaly(config=anomaly_config)
    elif anomaly_type == AnomalyType.STUCK:
        anomaly_config = StuckAnomalyConfig(**normalized_config)
        return StuckAnomaly(config=anomaly_config)
    elif anomaly_type == AnomalyType.NOISE_INCREASE:
        anomaly_config = NoiseIncreaseAnomalyConfig(**normalized_config)
        return NoiseIncreaseAnomaly(config=anomaly_config)
    elif anomaly_type == AnomalyType.OSCILLATION:
        anomaly_config = OscillationAnomalyConfig(**normalized_config)
        return OscillationAnomaly(config=anomaly_config)
    elif anomaly_type == AnomalyType.OFFSET:
        anomaly_config = OffsetAnomalyConfig(**normalized_config)
        return OffsetAnomaly(config=anomaly_config)
    else:
        raise ValueError(f"Unknown anomaly type: {anomaly_type}")


@router.post("/trigger", response_model=AnomalyResponse, status_code=200)
async def trigger_anomaly(
    request: AnomalyTriggerRequest,
    orchestrator: OrchestratorDep,
) -> AnomalyResponse:
    """Trigger an anomaly on specified sensors.

    Args:
        request: Anomaly trigger request.
        orchestrator: Orchestrator dependency.

    Returns:
        Created anomaly details.

    Raises:
        HTTPException: If anomaly creation fails.
    """
    try:
        anomaly_id = str(uuid.uuid4())

        # Create anomaly factory
        def anomaly_factory() -> Any:
            return _create_anomaly_from_request(request.anomaly_type, request.config)

        # Inject into sensors
        count = orchestrator.inject_anomaly_bulk(
            sensor_ids=request.sensor_ids,
            anomaly_factory=anomaly_factory,
            activate=True,
        )

        if count == 0:
            raise HTTPException(
                status_code=404, detail="No valid sensors found for anomaly injection"
            )

        # Track anomaly
        _active_anomalies[anomaly_id] = {
            "anomaly_id": anomaly_id,
            "anomaly_type": request.anomaly_type.value,
            "sensor_ids": request.sensor_ids[:count],
            "is_active": True,
            "status": "active",
            "activated_at": datetime.now(timezone.utc),
            "duration_seconds": request.duration_seconds,
            "config": request.config,
        }

        return AnomalyResponse(**_active_anomalies[anomaly_id])

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to trigger anomaly: {str(e)}")


@router.get("/active", response_model=AnomalyListResponse)
async def list_active_anomalies() -> AnomalyListResponse:
    """List all active anomalies.

    Returns:
        List of active anomalies.
    """
    anomalies = [AnomalyResponse(**data) for data in _active_anomalies.values()]
    return AnomalyListResponse(
        anomalies=anomalies,
        total=len(anomalies),
        count=len(anomalies),
    )


@router.delete("/{anomaly_id}", status_code=200)
async def cancel_anomaly(
    anomaly_id: str,
    orchestrator: OrchestratorDep,
) -> dict[str, str]:
    """Cancel an active anomaly.

    Args:
        anomaly_id: Anomaly identifier.
        orchestrator: Orchestrator dependency.

    Returns:
        Cancellation confirmation with status.

    Raises:
        HTTPException: If anomaly not found.
    """
    if anomaly_id not in _active_anomalies:
        raise HTTPException(status_code=404, detail=f"Anomaly not found: {anomaly_id}")

    anomaly_data = _active_anomalies[anomaly_id]

    # Clear anomalies from affected sensors
    for sensor_id in anomaly_data["sensor_ids"]:
        try:
            orchestrator.clear_anomalies(sensor_id)
        except Exception:
            pass  # Sensor might have been removed

    # Remove from tracking
    del _active_anomalies[anomaly_id]

    # Return JSON response with status
    return {
        "anomaly_id": anomaly_id,
        "status": "cancelled"
    }


@router.get("/scenarios", response_model=ScenarioListResponse)
async def list_scenarios() -> ScenarioListResponse:
    """List all available anomaly scenarios.

    Returns:
        List of predefined scenarios.
    """
    scenarios = [
        ScenarioResponse(
            name=s.name,
            description=s.description,
            system=s.system.value,
            anomaly_type=s.anomaly_type.value,
            sensor_pattern=s.sensor_pattern,
            default_config=s.config,
        )
        for s in ANOMALY_SCENARIOS.values()
    ]

    return ScenarioListResponse(
        scenarios=scenarios,
        total=len(scenarios),
        count=len(scenarios),
    )


@router.post("/scenarios/{scenario_name}", response_model=AnomalyResponse, status_code=200)
async def trigger_scenario(
    scenario_name: str,
    orchestrator: OrchestratorDep,
    request: ScenarioTriggerRequest = ScenarioTriggerRequest(),
) -> AnomalyResponse:
    """Trigger a predefined anomaly scenario.

    Args:
        scenario_name: Name of scenario to trigger.
        request: Scenario trigger request.
        orchestrator: Orchestrator dependency.

    Returns:
        Created anomaly details.

    Raises:
        HTTPException: If scenario not found or trigger fails.
    """
    # Find scenario
    scenario = ANOMALY_SCENARIOS.get(scenario_name)
    if scenario is None:
        raise HTTPException(status_code=404, detail=f"Scenario not found: {scenario_name}")

    # Get sensors matching pattern
    # Use fnmatch for glob-style pattern matching, or fall back to system matching
    import fnmatch

    all_sensors = orchestrator._batch_generator._sensors
    matching_sensors = [
        s
        for s in all_sensors
        if fnmatch.fnmatch(s.config.sensor_id, scenario.sensor_pattern)
    ]

    # If no exact pattern match, try matching by system as fallback
    if not matching_sensors:
        system_prefix = scenario.system.value.lower()
        matching_sensors = [
            s
            for s in all_sensors
            if s.config.sensor_id.startswith(system_prefix)
        ]

    if not matching_sensors:
        raise HTTPException(
            status_code=404, detail=f"No sensors match pattern: {scenario.sensor_pattern}"
        )

    sensor_ids = [s.config.sensor_id for s in matching_sensors]

    # Merge config
    config = {**scenario.config, **request.config_override}

    # Create trigger request
    trigger_request = AnomalyTriggerRequest(
        sensor_ids=sensor_ids,
        anomaly_type=scenario.anomaly_type,
        duration_seconds=config.get("duration_seconds"),
        config=config,
    )

    # Trigger anomaly
    response = await trigger_anomaly(trigger_request, orchestrator)

    # Add scenario name to response
    response_dict = response.model_dump()
    response_dict["scenario_name"] = scenario_name
    return AnomalyResponse(**response_dict)
