# PdM PoC

End-to-end Predictive Maintenance Proof of Concept for a smart building.

This project implements:

- Synthetic sensor data generation
- Real-time ingestion and anomaly detection
- Alert scoring and AI insights
- Operator-facing dashboard API and Web UI
- Telegram notifications for critical alerts

Documentation lives under `docs/`.

## Setup

This project uses `uv` for Python package management.

1. Install `uv`: `curl -LsSf https://astral.sh/uv/install.sh | sh` (or see official docs).
2. Install dependencies: `uv sync`.
3. Run tests: `./scripts/run_tests.sh`.

If you are a coding agent:

- Read `AGENTS.md` first.
- Then follow the instructions there.