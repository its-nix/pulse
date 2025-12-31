import logging
import os
import threading
import time

import uvicorn

from common.kafka import KafkaProducerAdapter
from services.synthetic_generator.generator import create_sensor
from services.synthetic_generator.http import app

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def run_generator(generator, stop_event: threading.Event):
    bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    producer = KafkaProducerAdapter(bootstrap_servers=bootstrap_servers)

    logger.info(f"Starting generator loop for {generator.sensor_id}")

    try:
        while not stop_event.is_set():
            reading = generator.generate_reading()
            producer.send("sensor.readings", reading, key=generator.sensor_id)

            # Sleep in small chunks to allow faster shutdown
            for _ in range(50):
                if stop_event.is_set():
                    break
                time.sleep(0.1)

    except Exception as e:
        logger.error(f"Generator loop failed: {e}")
    finally:
        producer.close()
        logger.info(f"Generator loop stopped for {generator.sensor_id}")


def main():
    sensors = []

    # =========================================================================
    # Electrical (215 sensors in real deployment)
    # =========================================================================
    sensors.append(create_sensor(
        sensor_type="PowerMeterSensor",
        sensor_id="ELEC_POWER_01",
        metadata={"floor": 1, "location": "Main Switchboard"}
    ))
    sensors.append(create_sensor(
        sensor_type="VoltageSensor",
        sensor_id="ELEC_VOLTAGE_01",
        metadata={"floor": 1, "location": "Main Distribution Panel"}
    ))
    sensors.append(create_sensor(
        sensor_type="THDSensor",
        sensor_id="ELEC_THD_01",
        metadata={"floor": 1, "location": "UPS Room"}
    ))

    # =========================================================================
    # HVAC (1,100 sensors in real deployment)
    # =========================================================================
    sensors.append(create_sensor(
        sensor_type="HVACSensor",
        sensor_id="HVAC_MOTOR_01",
        metadata={"floor": 42, "location": "Roof AHU-1"}
    ))
    sensors.append(create_sensor(
        sensor_type="TemperatureSensor",
        sensor_id="HVAC_TEMP_01",
        metadata={"floor": 10, "location": "Office Zone A"}
    ))
    sensors.append(create_sensor(
        sensor_type="HumiditySensor",
        sensor_id="HVAC_HUMID_01",
        metadata={"floor": 10, "location": "Office Zone A"}
    ))
    sensors.append(create_sensor(
        sensor_type="CO2Sensor",
        sensor_id="HVAC_CO2_01",
        metadata={"floor": 5, "location": "Conference Room 1"}
    ))
    sensors.append(create_sensor(
        sensor_type="AirflowSensor",
        sensor_id="HVAC_AIRFLOW_01",
        metadata={"floor": 42, "location": "Supply Duct AHU-1"}
    ))
    sensors.append(create_sensor(
        sensor_type="PressureSensor",
        sensor_id="HVAC_PRESSURE_01",
        metadata={"floor": 42, "location": "Filter Bank AHU-1"}
    ))

    # =========================================================================
    # Plumbing (185 sensors in real deployment)
    # =========================================================================
    sensors.append(create_sensor(
        sensor_type="LeakSensor",
        sensor_id="PLUMB_LEAK_01",
        metadata={"floor": -1, "location": "Pump Room"}
    ))

    # =========================================================================
    # Fire Safety (2,770 sensors in real deployment)
    # =========================================================================
    sensors.append(create_sensor(
        sensor_type="SmokeDetectorSensor",
        sensor_id="FIRE_SMOKE_01",
        metadata={"floor": 2, "location": "Server Room"}
    ))
    sensors.append(create_sensor(
        sensor_type="HeatSensor",
        sensor_id="FIRE_HEAT_01",
        metadata={"floor": 0, "location": "Kitchen"}
    ))
    sensors.append(create_sensor(
        sensor_type="SprinklerSensor",
        sensor_id="FIRE_SPRINKLER_01",
        metadata={"floor": -1, "location": "Sprinkler Riser Room"}
    ))

    # =========================================================================
    # Lighting (2,210 sensors in real deployment)
    # =========================================================================
    sensors.append(create_sensor(
        sensor_type="OccupancySensor",
        sensor_id="LIGHT_OCCUP_01",
        metadata={"floor": 15, "location": "Open Office"}
    ))
    sensors.append(create_sensor(
        sensor_type="LightLevelSensor",
        sensor_id="LIGHT_LUX_01",
        metadata={"floor": 15, "location": "Open Office"}
    ))
    sensors.append(create_sensor(
        sensor_type="EmergencyLightSensor",
        sensor_id="LIGHT_EMERG_01",
        metadata={"floor": 10, "location": "Stairwell A"}
    ))

    # =========================================================================
    # Security (510 sensors in real deployment)
    # =========================================================================
    sensors.append(create_sensor(
        sensor_type="MotionSensor",
        sensor_id="SEC_MOTION_01",
        metadata={"floor": 0, "location": "Lobby"}
    ))
    sensors.append(create_sensor(
        sensor_type="AccessControlSensor",
        sensor_id="SEC_ACCESS_01",
        metadata={"floor": 0, "location": "Main Entrance"}
    ))

    # =========================================================================
    # Elevators (100 sensors in real deployment)
    # =========================================================================
    sensors.append(create_sensor(
        sensor_type="ElevatorPositionSensor",
        sensor_id="ELEV_POS_01",
        metadata={"floor": 0, "location": "Elevator Bank A - Cab 1"}
    ))
    sensors.append(create_sensor(
        sensor_type="ElevatorDoorSensor",
        sensor_id="ELEV_DOOR_01",
        metadata={"floor": 0, "location": "Elevator Bank A - Cab 1"}
    ))
    sensors.append(create_sensor(
        sensor_type="ElevatorLoadSensor",
        sensor_id="ELEV_LOAD_01",
        metadata={"floor": 0, "location": "Elevator Bank A - Cab 1"}
    ))

    # =========================================================================
    # Environmental (570 sensors in real deployment)
    # =========================================================================
    sensors.append(create_sensor(
        sensor_type="AirQualitySensor",
        sensor_id="ENV_AQI_01",
        metadata={"floor": 20, "location": "Executive Floor"}
    ))
    sensors.append(create_sensor(
        sensor_type="VibrationSensor",
        sensor_id="ENV_VIBR_01",
        metadata={"floor": 42, "location": "Mechanical Room"}
    ))
    sensors.append(create_sensor(
        sensor_type="FloodSensor",
        sensor_id="ENV_FLOOD_01",
        metadata={"floor": -8, "location": "Basement Sump"}
    ))

    # =========================================================================
    # Smart Rooms (500 sensors in real deployment)
    # =========================================================================
    sensors.append(create_sensor(
        sensor_type="SmartRoomSensor",
        sensor_id="ROOM_COMFORT_01",
        metadata={"floor": 30, "location": "Board Room"}
    ))

    # =========================================================================
    # Parking (510 sensors in real deployment)
    # =========================================================================
    sensors.append(create_sensor(
        sensor_type="ParkingOccupancySensor",
        sensor_id="PARK_OCCUP_01",
        metadata={"floor": -2, "location": "Zone A"}
    ))

    # =========================================================================
    # Other Systems (718 sensors in real deployment)
    # =========================================================================
    sensors.append(create_sensor(
        sensor_type="WasteBinSensor",
        sensor_id="WASTE_BIN_01",
        metadata={"floor": 0, "location": "Cafeteria"}
    ))
    sensors.append(create_sensor(
        sensor_type="IrrigationSensor",
        sensor_id="IRRIG_SOIL_01",
        metadata={"floor": 42, "location": "Rooftop Garden"}
    ))
    sensors.append(create_sensor(
        sensor_type="KitchenSensor",
        sensor_id="KITCHEN_FRIDGE_01",
        metadata={"floor": 0, "location": "Staff Kitchen"}
    ))

    # Attach generators to app state so HTTP endpoints can access them
    app.state.generators = sensors

    # Start generator threads
    stop_event = threading.Event()
    threads = []

    for sensor in sensors:
        t = threading.Thread(
            target=run_generator,
            args=(sensor, stop_event),
            daemon=True
        )
        t.start()
        threads.append(t)

    # Start HTTP server
    port = int(os.getenv("PORT", 8000))
    host = os.getenv("HOST", "0.0.0.0")

    logger.info(f"Starting HTTP server on {host}:{port}")
    try:
        uvicorn.run(app, host=host, port=port)
    finally:
        logger.info("Shutting down...")
        stop_event.set()
        for t in threads:
            t.join(timeout=5)


if __name__ == "__main__":
    main()
