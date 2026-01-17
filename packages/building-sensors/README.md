# Building Sensors

A comprehensive Python package for generating realistic synthetic building sensor data with support for Kafka and MQTT streaming, high-fidelity temporal patterns, and runtime API control.

## Features

- **9,388 Sensors Across 11 Building Systems**: Electrical, HVAC, Plumbing, Fire Safety, Lighting, Security, Elevators, Environmental, Smart Rooms, Parking, and Other systems
- **High Realism**: Time-of-day patterns, day-of-week variations, seasonal adjustments, occupancy correlation, and realistic noise
- **Anomaly Injection**: Spike, drift, dropout, stuck, noise increase, oscillation, and offset anomalies with 20+ predefined scenarios
- **Streaming Support**: Kafka (confluent-kafka) and MQTT (paho-mqtt) adapters for real-time data publishing
- **Runtime API Control**: Full FastAPI-based REST API for sensor management, anomaly triggering, and streaming control
- **Standalone Package**: Pip-installable with optional dependencies for minimal base installation

## Installation

### Basic Installation

```bash
pip install building-sensors
```

### With Kafka Support

```bash
pip install building-sensors[kafka]
```

### With MQTT Support

```bash
pip install building-sensors[mqtt]
```

### With API Support

```bash
pip install building-sensors[api]
```

### Full Installation

```bash
pip install building-sensors[all]
```

## Quick Start

### Basic Usage

```python
from building_sensors.config.presets import PoalimCenterPreset
from building_sensors.generators.orchestrator import BuildingOrchestrator

# Create building configuration
building_config = PoalimCenterPreset.create_building_config()

# Create all sensors (9,388 sensors)
sensors = PoalimCenterPreset.create_all_sensors()

# Create orchestrator
orchestrator = BuildingOrchestrator(
    building_config=building_config,
    sensors=sensors
)

# Generate readings
readings = orchestrator.generate_readings()
print(f"Generated {len(readings)} sensor readings")
```

### With Kafka Streaming

```python
from building_sensors.config.presets import PoalimCenterPreset
from building_sensors.generators.orchestrator import BuildingOrchestrator
from building_sensors.streaming.kafka import KafkaStreamingAdapter
import asyncio

# Setup
building_config = PoalimCenterPreset.create_building_config()
sensors = PoalimCenterPreset.create_all_sensors()
orchestrator = BuildingOrchestrator(building_config, sensors)

# Configure Kafka adapter
kafka_adapter = KafkaStreamingAdapter(
    bootstrap_servers="localhost:9092",
    topic="building.sensors"
)

# Add adapter and start streaming
async def main():
    await kafka_adapter.connect()
    orchestrator.add_streaming_adapter(kafka_adapter)

    # Set interval to 60 seconds
    orchestrator.stream_interval = 60.0

    # Start streaming
    await orchestrator.start_streaming()

    # Let it run...
    await asyncio.sleep(300)  # 5 minutes

    # Stop
    await orchestrator.stop_streaming()
    await orchestrator.shutdown()

asyncio.run(main())
```

### With FastAPI Runtime Control

```python
from building_sensors.api import create_app
from building_sensors.config.presets import PoalimCenterPreset
from building_sensors.generators.orchestrator import BuildingOrchestrator
import uvicorn

# Setup orchestrator
building_config = PoalimCenterPreset.create_building_config()
sensors = PoalimCenterPreset.create_all_sensors()
orchestrator = BuildingOrchestrator(building_config, sensors)

# Create FastAPI app
app = create_app(orchestrator)

# Run server
uvicorn.run(app, host="0.0.0.0", port=8000)
```

Then access the API:

- Health: `GET http://localhost:8000/health`
- Status: `GET http://localhost:8000/api/v1/status`
- List sensors: `GET http://localhost:8000/api/v1/sensors`
- Trigger anomaly: `POST http://localhost:8000/api/v1/anomalies/trigger`
- Start streaming: `POST http://localhost:8000/api/v1/streaming/start`

### Anomaly Injection

```python
from building_sensors.anomalies.types import SpikeAnomaly, SpikeAnomalyConfig
from building_sensors.core.types import AnomalyType

# Create anomaly with config
config = SpikeAnomalyConfig(
    spike_multiplier=5.0,
    spike_direction="up",
    duration_seconds=300  # 5 minutes
)
spike = SpikeAnomaly(config=config)

# Activate and inject into sensor
spike.activate()
sensor = orchestrator.get_sensor("hvac_temp_001")
sensor.add_anomaly(spike)

# Or use predefined scenarios via API
# POST /api/v1/anomalies/scenarios/hvac_temp_drift
```

## API Endpoints

### Health & Status

- `GET /health` - Health check
- `GET /ready` - Readiness check
- `GET /api/v1/status` - System status

### Sensors

- `GET /api/v1/sensors` - List sensors (with filtering)
- `GET /api/v1/sensors/{sensor_id}` - Get sensor details
- `POST /api/v1/sensors` - Create sensor
- `DELETE /api/v1/sensors/{sensor_id}` - Delete sensor
- `POST /api/v1/sensors/generate` - Generate readings

### Anomalies

- `POST /api/v1/anomalies/trigger` - Trigger anomaly
- `GET /api/v1/anomalies/active` - List active anomalies
- `DELETE /api/v1/anomalies/{anomaly_id}` - Cancel anomaly
- `GET /api/v1/anomalies/scenarios` - List scenarios
- `POST /api/v1/anomalies/scenarios/{name}` - Trigger scenario

### Streaming

- `GET /api/v1/streaming` - Get streaming status
- `POST /api/v1/streaming/start` - Start streaming
- `POST /api/v1/streaming/stop` - Stop streaming

## Building Systems

| System | Sensor Count | Sensor Types |
|--------|--------------|--------------|
| Electrical | 215 | Power meters, voltage, current, THD, power factor |
| HVAC | 1,100 | Temperature, humidity, CO2, airflow, pressure, VAV |
| Plumbing | 185 | Water meters, leak detectors, pressure, tank level |
| Fire Safety | 2,770 | Smoke detectors, heat sensors, sprinklers, fire doors |
| Lighting | 2,210 | Occupancy, daylight, light levels, switches, emergency |
| Security | 510 | Motion, access control, door contacts, CCTV, glass break |
| Elevators | 100 | Position, door status, load, speed, status |
| Environmental | 570 | Air quality, VOC, PM2.5, vibration, flood, noise |
| Smart Rooms | 500 | Multi-sensors, room controllers |
| Parking | 510 | Occupancy, LPR cameras, barriers, guidance |
| Other | 718 | Kitchen, waste, irrigation, solar, battery, generator |

**Total: 9,388 sensors**

## Architecture

```
building-sensors/
├── core/           # Base types, protocols, exceptions
├── models/         # Sensor models and building topology
│   ├── systems/    # 11 building system implementations
│   └── base.py     # BaseSensor ABC
├── patterns/       # Temporal pattern engines
├── anomalies/      # Anomaly injection system
├── generators/     # Orchestrator and batch generation
├── streaming/      # Kafka, MQTT, in-memory adapters
├── config/         # Settings, topology loader, presets
└── api/            # FastAPI runtime control
```

## Configuration

### Environment Variables

```bash
# Sensor settings
SENSOR_DEFAULT_NOISE_STD=1.0
SENSOR_ENABLE_PATTERNS=true
SENSOR_RANDOM_SEED=42

# Streaming settings
STREAMING_INTERVAL_SECONDS=60.0
STREAMING_BATCH_SIZE=1000
STREAMING_ENABLED=false

# Kafka settings
KAFKA_BOOTSTRAP_SERVERS=localhost:9092
KAFKA_TOPIC=building.sensors
KAFKA_COMPRESSION_TYPE=gzip

# MQTT settings
MQTT_BROKER_HOST=localhost
MQTT_BROKER_PORT=1883
MQTT_TOPIC_PREFIX=building/sensors
MQTT_QOS=1

# API settings
API_HOST=0.0.0.0
API_PORT=8000
API_CORS_ENABLED=true
```

## Development

### Requirements

- Python 3.11+
- Optional: confluent-kafka, paho-mqtt, fastapi, uvicorn

### Building from Source

```bash
git clone <repository>
cd packages/building-sensors
pip install -e ".[all,dev]"
```

### Running Tests

The package includes a comprehensive test suite with 173 unit tests covering all major components.

```bash
# Run all tests
pytest tests/

# Run with coverage
pytest tests/ --cov=building_sensors --cov-report=html

# Run specific test file
pytest tests/unit/test_anomalies.py -v

# Run integration tests (requires Docker for Kafka/MQTT)
pytest tests/integration/ -m integration -v
```

**Test Coverage:**
- ✅ 173/173 unit tests passing (100%)
- Core types and exceptions
- All 11 building system sensors
- All 7 anomaly types
- Pattern engines and temporal variations
- Generators and orchestration
- Streaming adapters (in-memory, Kafka, MQTT)
- Configuration and presets
- API endpoints

## License

MIT License

## Contributing

Contributions welcome! Please open an issue or submit a pull request.

## Credits

Developed for the Poalim Center Predictive Maintenance MVP project.
