# Synthetic Generator Service

Service for generating realistic building sensor data for the Poalim Center Predictive Maintenance MVP.

## Overview

This service wraps the `building-sensors` package and provides:
- Real-time sensor data generation (9,388 sensors across 11 building systems)
- Streaming to Kafka for downstream consumption
- REST API for runtime control (start/stop streaming, inject anomalies, query sensors)
- Health checks and monitoring endpoints

## Features

- **9,388 Sensors**: Electrical, HVAC, Plumbing, Fire Safety, Lighting, Security, Elevators, Environmental, Smart Rooms, Parking, and Other systems
- **Realistic Patterns**: Time-of-day, day-of-week, seasonal variations, and occupancy correlation
- **Anomaly Injection**: Spike, drift, dropout, stuck, noise increase, oscillation, and offset anomalies
- **Kafka Streaming**: High-throughput data publishing to Kafka topics
- **REST API**: Full control over sensor generation and anomaly scenarios

## Quick Start

### Running Locally

1. **Install dependencies:**
```bash
cd services/synthetic-generator
pip install -e ".[dev]"
```

2. **Configure environment:**
```bash
cp .env.example .env
# Edit .env with your configuration
```

3. **Run the service:**
```bash
python -m synthetic_generator.main
```

The service will start on http://localhost:8000

### Running with Docker

1. **Build the image:**
```bash
docker build -t synthetic-generator:latest -f services/synthetic-generator/Dockerfile .
```

2. **Run the container:**
```bash
docker run -d \
  --name synthetic-generator \
  -p 8000:8000 \
  --env-file services/synthetic-generator/.env \
  synthetic-generator:latest
```

### Running with Docker Compose

```bash
docker-compose up -d synthetic-generator
```

## API Endpoints

### Health & Status

- `GET /health` - Health check
- `GET /ready` - Readiness check
- `GET /api/v1/status` - System status (sensor count, systems, streaming status)

### Sensors

- `GET /api/v1/sensors` - List all sensors (with optional filters: system, floor, zone)
- `GET /api/v1/sensors/{sensor_id}` - Get sensor details
- `POST /api/v1/sensors` - Create new sensor
- `DELETE /api/v1/sensors/{sensor_id}` - Delete sensor
- `POST /api/v1/sensors/generate` - Generate readings (optional: system filter)

### Anomalies

- `POST /api/v1/anomalies/trigger` - Trigger anomaly on sensor(s)
- `GET /api/v1/anomalies/active` - List active anomalies
- `DELETE /api/v1/anomalies/{anomaly_id}` - Cancel anomaly
- `GET /api/v1/anomalies/scenarios` - List predefined scenarios
- `POST /api/v1/anomalies/scenarios/{name}` - Trigger scenario

### Streaming

- `GET /api/v1/streaming` - Get streaming status
- `POST /api/v1/streaming/start` - Start streaming to Kafka
- `POST /api/v1/streaming/stop` - Stop streaming

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SERVICE_HOST` | 0.0.0.0 | Service bind host |
| `SERVICE_PORT` | 8000 | Service bind port |
| `SERVICE_LOG_LEVEL` | info | Log level (debug, info, warning, error) |
| `KAFKA_BOOTSTRAP_SERVERS` | kafka:9092 | Kafka broker address |
| `KAFKA_TOPIC` | sensor.readings | Kafka topic for sensor data |
| `STREAMING_INTERVAL_SECONDS` | 60.0 | Interval between streaming batches (seconds) |
| `STREAMING_ENABLED` | true | Enable streaming on startup |
| `SENSOR_ENABLE_PATTERNS` | true | Enable realistic temporal patterns |

See `.env.example` for full list of configuration options.

## Usage Examples

### Start Streaming

```bash
curl -X POST http://localhost:8000/api/v1/streaming/start \
  -H "Content-Type: application/json" \
  -d '{"interval_seconds": 30.0}'
```

### Trigger Spike Anomaly

```bash
curl -X POST http://localhost:8000/api/v1/anomalies/trigger \
  -H "Content-Type: application/json" \
  -d '{
    "sensor_ids": ["hvac_temp_001"],
    "anomaly_type": "spike",
    "config": {
      "spike_multiplier": 10.0,
      "direction": "up",
      "duration_seconds": 300
    }
  }'
```

### List Sensors by System

```bash
curl http://localhost:8000/api/v1/sensors?system=electrical
```

### Generate Readings

```bash
curl -X POST http://localhost:8000/api/v1/sensors/generate?system=hvac
```

## Monitoring

### Health Checks

The service exposes health check endpoints for monitoring:

```bash
# Health check
curl http://localhost:8000/health

# Readiness check
curl http://localhost:8000/ready

# System status
curl http://localhost:8000/api/v1/status
```

### Metrics

The service logs key metrics:
- Sensor count per system
- Streaming status and interval
- Active anomalies
- Kafka connection status

## Development

### Running Tests

```bash
cd services/synthetic-generator
pytest tests/
```

### Code Quality

```bash
# Format code
black src/

# Lint code
ruff check src/
```

## Architecture

```
synthetic-generator/
├── src/
│   └── synthetic_generator/
│       ├── __init__.py
│       ├── config.py          # Service configuration
│       └── main.py            # Entry point (creates app + orchestrator)
├── tests/
│   └── test_service.py        # Service tests
├── Dockerfile                  # Container image
├── pyproject.toml             # Dependencies
├── .env.example               # Environment template
└── README.md                  # This file
```

## Troubleshooting

### Kafka Connection Issues

If the service fails to connect to Kafka:
1. Check `KAFKA_BOOTSTRAP_SERVERS` is correct
2. Verify Kafka is running: `docker ps | grep kafka`
3. Check network connectivity: `telnet kafka 9092`

The service will continue running without streaming if Kafka is unavailable.

### High Memory Usage

With 9,388 sensors, the service may use 500MB-1GB of memory. This is normal. To reduce memory:
- Reduce the number of sensors (edit PoalimCenterPreset)
- Reduce streaming batch size (`STREAMING_BATCH_SIZE`)
- Increase streaming interval (`STREAMING_INTERVAL_SECONDS`)

### Slow Startup

Initial sensor creation takes 10-30 seconds for 9,388 sensors. This is expected. The service will log progress.

## License

MIT License

## Support

For issues, questions, or contributions, please open an issue in the repository.
