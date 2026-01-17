"""Synthetic generator service entry point."""

import asyncio
import logging
from contextlib import asynccontextmanager

import uvicorn
from building_sensors.api import create_app
from building_sensors.config import KafkaSettings, StreamingSettings
from building_sensors.config.presets import PoalimCenterPreset
from building_sensors.generators.orchestrator import BuildingOrchestrator
from building_sensors.streaming.kafka import KafkaStreamingAdapter
from fastapi import FastAPI

from synthetic_generator.config import ServiceSettings

logger = logging.getLogger(__name__)


def create_orchestrator() -> BuildingOrchestrator:
    """Create and configure building orchestrator with all sensors.

    Returns:
        Configured BuildingOrchestrator with 9,388 sensors.
    """
    logger.info("Creating building configuration...")
    building_config = PoalimCenterPreset.create_building_config()

    logger.info("Creating sensors (this may take a moment)...")
    sensors = PoalimCenterPreset.create_all_sensors()
    logger.info(f"Created {len(sensors)} sensors across 11 building systems")

    orchestrator = BuildingOrchestrator(
        building_config=building_config,
        sensors=sensors,
    )

    # Set streaming interval
    streaming_settings = StreamingSettings()
    orchestrator.stream_interval = streaming_settings.interval_seconds

    logger.info(f"Orchestrator created with {orchestrator.sensor_count} sensors")
    return orchestrator


async def setup_streaming(orchestrator: BuildingOrchestrator) -> None:
    """Configure and connect streaming adapters.

    Args:
        orchestrator: BuildingOrchestrator to configure.
    """
    try:
        # Configure Kafka adapter
        kafka_settings = KafkaSettings()
        logger.info(f"Configuring Kafka adapter: {kafka_settings.bootstrap_servers}")

        kafka_adapter = KafkaStreamingAdapter(
            bootstrap_servers=kafka_settings.bootstrap_servers,
            topic=kafka_settings.topic,
            client_id=kafka_settings.client_id,
            compression_type=kafka_settings.compression_type,
            acks=kafka_settings.acks,
            retries=kafka_settings.retries,
        )

        # Connect to Kafka
        logger.info("Connecting to Kafka...")
        await kafka_adapter.connect()
        logger.info("Kafka connection established")

        # Attach adapter to orchestrator
        orchestrator.add_streaming_adapter(kafka_adapter)
        logger.info("Kafka adapter attached to orchestrator")

    except Exception as e:
        logger.error(f"Failed to setup streaming: {e}")
        # Don't fail startup - service can still function without streaming
        logger.warning("Service will continue without streaming capability")


def create_service_app() -> FastAPI:
    """Create configured FastAPI app for synthetic generator service.

    Returns:
        Configured FastAPI application.
    """
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    logger.info("Initializing Synthetic Generator Service...")

    # Create orchestrator
    orchestrator = create_orchestrator()

    # Create FastAPI app
    app = create_app(
        orchestrator=orchestrator,
        title="Synthetic Generator Service",
        description="Generates realistic building sensor data for Poalim Center predictive maintenance",
        version="0.1.0",
        cors_enabled=True,
    )

    # Add startup event to setup streaming
    @app.on_event("startup")
    async def startup():
        logger.info("Service startup: configuring streaming...")
        await setup_streaming(orchestrator)
        logger.info("Service startup complete")

    @app.on_event("shutdown")
    async def shutdown():
        logger.info("Service shutdown initiated...")
        await orchestrator.shutdown()
        logger.info("Service shutdown complete")

    return app


def main():
    """Run the synthetic generator service."""
    settings = ServiceSettings()

    logger.info(f"Starting {settings.service_name} v{settings.service_version}")
    logger.info(f"Host: {settings.host}:{settings.port}")
    logger.info(f"Log level: {settings.log_level}")

    app = create_service_app()

    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        reload=settings.reload,
        workers=settings.workers,
    )


if __name__ == "__main__":
    main()
