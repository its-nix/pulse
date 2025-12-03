# Service: synthetic-generator

## Responsibility

Generate synthetic sensor data and publish it to Kafka topic `sensor.readings`.

## Architecture

### Sensor Class Hierarchy

```
BaseSensor (ABC)
    Abstract base class defining the sensor interface.
    
LinearRampSensor(BaseSensor)
    Base implementation for sensors with linear ramp anomalies.
    
Concrete Sensors (all inherit from LinearRampSensor):
    - Electrical: PowerMeterSensor, VoltageSensor, THDSensor
    - HVAC: HVACSensor, TemperatureSensor, HumiditySensor, CO2Sensor, 
            AirflowSensor, PressureSensor
    - Plumbing: LeakSensor
    - Fire Safety: SmokeDetectorSensor, HeatSensor, SprinklerSensor
    - Lighting: OccupancySensor, LightLevelSensor, EmergencyLightSensor
    - Security: MotionSensor, AccessControlSensor
    - Elevators: ElevatorPositionSensor, ElevatorDoorSensor, ElevatorLoadSensor
    - Environmental: AirQualitySensor, VibrationSensor, FloodSensor
    - Smart Rooms: SmartRoomSensor
    - Parking: ParkingOccupancySensor
    - Other: WasteBinSensor, IrrigationSensor, KitchenSensor
```

Each sensor class has sensible defaults for:
- `normal_baseline` - typical operating value
- `anomaly_target` - value indicating a problem
- `unit` - measurement unit (e.g., "kW", "°C", "ppm")
- `system` - building system category

### Multi-Sensor Demo

The service runs 27 sensors simultaneously (one of each type), each in its own thread.
When `/demo/start` is called, all sensors reset and schedule anomalies after 5 seconds.

## Milestone M1 Scope

For M1, the primary focus is the plumbing sensor:

- `LEAK_SENSOR_01` (LeakSensor class)

Behaviors:

- Normal phase:
  - Baseline water_flow around 0.5 with small random noise.
- Leak phase:
  - Baseline gradually increases toward ~3.0 over several minutes.
- Emit a reading every 5 seconds.

## Interfaces

- Output:
  - Kafka topic: `sensor.readings`
  - Payload: see `docs/EVENTS.md` (`sensor.readings`).
- Control:
  - HTTP endpoint `POST /demo/start`:
    - Resets all sensors to normal state.
    - Schedules anomaly phase to begin after ~5 seconds.
  - HTTP endpoint `POST /demo/reset`:
    - Resets to normal phase and stops demo.

## Configuration (env variables)

- `KAFKA_BOOTSTRAP_SERVERS`
- `PORT` - HTTP server port (default: 8000)
- `HOST` - HTTP server host (default: 0.0.0.0)
- M1 EWMA-related parameters do not live here; they live in `anomaly-service`.

## Files

- `generator.py` - Sensor class definitions
- `main.py` - Entry point, sensor instantiation, thread management
- `http.py` - FastAPI endpoints for demo control