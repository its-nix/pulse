"""Streaming control router."""

from typing import Any

from fastapi import APIRouter, HTTPException

from building_sensors.api.dependencies import OrchestratorDep
from building_sensors.api.schemas import StreamingStartRequest, StreamingStatusResponse

router = APIRouter(prefix="/api/v1/streaming", tags=["streaming"])


@router.get("", response_model=StreamingStatusResponse)
async def get_streaming_status(orchestrator: OrchestratorDep) -> StreamingStatusResponse:
    """Get streaming status.

    Args:
        orchestrator: Orchestrator dependency.

    Returns:
        Streaming status information.
    """
    adapter_statuses = [
        adapter.get_status() for adapter in orchestrator._streaming_adapters
    ]

    return StreamingStatusResponse(
        is_streaming=orchestrator.is_streaming,
        interval_seconds=orchestrator.stream_interval,
        adapter_count=len(orchestrator._streaming_adapters),
        adapters=adapter_statuses,
    )


@router.post("/start", response_model=StreamingStatusResponse)
async def start_streaming(
    request: StreamingStartRequest,
    orchestrator: OrchestratorDep,
) -> StreamingStatusResponse:
    """Start streaming sensor data.

    Args:
        request: Start request.
        orchestrator: Orchestrator dependency.

    Returns:
        Updated streaming status.

    Raises:
        HTTPException: If streaming fails to start.
    """
    try:
        # Update interval if provided
        if request.interval_seconds is not None:
            orchestrator.stream_interval = request.interval_seconds

        # Start streaming
        await orchestrator.start_streaming()

        return await get_streaming_status(orchestrator)

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to start streaming: {str(e)}")


@router.post("/stop", response_model=StreamingStatusResponse)
async def stop_streaming(orchestrator: OrchestratorDep) -> StreamingStatusResponse:
    """Stop streaming sensor data.

    Args:
        orchestrator: Orchestrator dependency.

    Returns:
        Updated streaming status.
    """
    await orchestrator.stop_streaming()
    return await get_streaming_status(orchestrator)
