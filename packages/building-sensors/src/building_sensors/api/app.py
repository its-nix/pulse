"""FastAPI application factory."""

from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from building_sensors.api.dependencies import set_orchestrator
from building_sensors.api.routers import anomalies, health, sensors, streaming
from building_sensors.generators.orchestrator import BuildingOrchestrator


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """FastAPI lifespan context manager.

    Handles startup and shutdown of the orchestrator.

    Args:
        app: FastAPI application instance.

    Yields:
        None
    """
    # Startup: orchestrator is already set via set_orchestrator()
    yield

    # Shutdown: cleanup orchestrator
    orchestrator = app.state.orchestrator
    if orchestrator:
        await orchestrator.shutdown()


def create_app(
    orchestrator: BuildingOrchestrator,
    title: str = "Building Sensors API",
    description: str = "Runtime control API for building sensor data generation",
    version: str = "0.1.0",
    cors_enabled: bool = True,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    """Create FastAPI application.

    Args:
        orchestrator: BuildingOrchestrator instance to use.
        title: API title.
        description: API description.
        version: API version.
        cors_enabled: Enable CORS middleware.
        cors_origins: Allowed CORS origins (default: ["*"]).

    Returns:
        Configured FastAPI application.
    """
    app = FastAPI(
        title=title,
        description=description,
        version=version,
        lifespan=lifespan,
    )

    # Store orchestrator in app state and set dependency
    app.state.orchestrator = orchestrator
    set_orchestrator(orchestrator)

    # Add CORS middleware
    if cors_enabled:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins or ["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # Include routers
    app.include_router(health.router)
    app.include_router(sensors.router)
    app.include_router(anomalies.router)
    app.include_router(streaming.router)

    return app
