import asyncio
import logging

from fastapi import BackgroundTasks, FastAPI

from services.synthetic_generator.generator import BaseSensor

logger = logging.getLogger(__name__)

app = FastAPI(title="Synthetic Generator API")

@app.post("/demo/start")
async def start_demo(background_tasks: BackgroundTasks):
    """
    Resets all sensors and schedules anomalies to start shortly.
    """
    if not hasattr(app.state, "generators"):
        return {"error": "Generators not initialized"}
    
    generators = app.state.generators
    
    logger.info("Received /demo/start request. Resetting sensors and scheduling anomalies.")
    
    # Reset all sensors
    for sensor in generators:
        sensor.reset()
    
    # Schedule anomalies
    background_tasks.add_task(schedule_anomalies, generators)
    
    return {"status": "ok", "message": "Simulation scheduled to start in 5 seconds"}

async def schedule_anomalies(generators: list[BaseSensor]):
    await asyncio.sleep(5)
    logger.info("Triggering anomalies now.")
    for sensor in generators:
        sensor.trigger_anomaly()
