"""FastAPI dependencies and dependency injection."""

from typing import Annotated

from fastapi import Depends

from building_sensors.generators.orchestrator import BuildingOrchestrator

# Global orchestrator instance (set by create_app)
_orchestrator: BuildingOrchestrator | None = None


def set_orchestrator(orchestrator: BuildingOrchestrator) -> None:
    """Set the global orchestrator instance.

    Args:
        orchestrator: BuildingOrchestrator instance to use.
    """
    global _orchestrator
    _orchestrator = orchestrator


def get_orchestrator() -> BuildingOrchestrator:
    """Get the orchestrator dependency.

    Returns:
        BuildingOrchestrator instance.

    Raises:
        RuntimeError: If orchestrator not initialized.
    """
    if _orchestrator is None:
        raise RuntimeError("Orchestrator not initialized. Call set_orchestrator() first.")
    return _orchestrator


# Type alias for cleaner router signatures
OrchestratorDep = Annotated[BuildingOrchestrator, Depends(get_orchestrator)]
