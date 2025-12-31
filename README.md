# PdM PoC

End-to-end Predictive Maintenance Proof of Concept for a smart building with 9K+ sensors.

**Project:** Poalim Center, Tel Aviv - AI/ML platform layer for Building Management Systems

## What It Does

This PoC demonstrates predictive maintenance capabilities:

- **Sensor Data Simulation**: Realistic sensor data generation across plumbing, HVAC, electrical, and other building systems
- **Real-time Anomaly Detection**: Custom ML algorithms (EWMA drift detection, extensible to advanced models)
- **Intelligent Alerting**: Priority-based alert generation with severity mapping
- **AI-Powered Insights**: Native LLM integration via Ollama for automated root cause analysis and recommendations
- **Operator Dashboards**: ThingsBoard integration for real-time monitoring and alarm management

## Architecture

- **Event-Driven**: Kafka message bus for real-time data pipeline
- **Microservices**: 5 specialized services (generator, ingestion, anomaly, alert, thingsboard-bridge)
- **Time-Series Storage**: Postgres + TimescaleDB for 5-year data retention
- **AI-Native**: ThingsBoard + Ollama for local LLM-powered insights (no external API costs)
- **Visualization**: ThingsBoard IoT platform for operator dashboards

Documentation lives under [docs/](docs/).

## Quick Start

```bash
./quick-start.sh
```

This will:
1. Start all services (Kafka, Postgres, ThingsBoard, Ollama, etc.)
2. Pull the AI model (llama3.2:3b)
3. Show next steps for configuring AI insights in ThingsBoard UI

Then configure AI in ThingsBoard UI (5 minutes):
- See **config/OLLAMA_AI_SETUP.md** for step-by-step guide
- Configure AI model, create rule chain, test insights

## Development Setup

This project uses `uv` for Python package management.

1. Install `uv`: `curl -LsSf https://astral.sh/uv/install.sh | sh` (or see official docs).
2. Install dependencies: `uv sync`.
3. Run tests: `./scripts/run_tests.sh`.

If you are a coding agent:

- Read `AGENTS.md` first.
- Then follow the instructions there.

## Credentials

### ThingsBoard
- **URL**: http://localhost:9090
- **Username**: tenant@thingsboard.org
- **Password**: tenant
