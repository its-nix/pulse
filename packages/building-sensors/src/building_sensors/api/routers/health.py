"""Health check router."""

from datetime import datetime, timezone

from fastapi import APIRouter

from building_sensors.api.dependencies import OrchestratorDep
from building_sensors.api.schemas import HealthResponse, StatusResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """Health check endpoint.

    Returns:
        Health status.
    """
    return HealthResponse(
        status="healthy",
        timestamp=datetime.now(timezone.utc),
        version="0.1.0",
    )


@router.get("/ready", response_model=HealthResponse)
async def readiness_check(orchestrator: OrchestratorDep) -> HealthResponse:
    """Readiness check endpoint.

    Verifies that orchestrator is initialized and ready.

    Args:
        orchestrator: Orchestrator dependency.

    Returns:
        Readiness status.
    """
    return HealthResponse(
        status="ready" if orchestrator.sensor_count > 0 else "not_ready",
        timestamp=datetime.now(timezone.utc),
        version="0.1.0",
    )


@router.get("/api/v1/status", response_model=StatusResponse)
async def get_status(orchestrator: OrchestratorDep) -> StatusResponse:
    """Get system status.

    Args:
        orchestrator: Orchestrator dependency.

    Returns:
        System status information.
    """
    status = orchestrator.get_status()
    return StatusResponse(**status)
