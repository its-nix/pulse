# Agent Log

## 2025-12-02
- **Task S1 (Database Setup)**: Created `init_db.sql`, `seed_sensors.sql`, `init_timescale.sql` and updated `docker-compose.yml`. Seeded multiple sensor types (Leak, HVAC, Elec, Fire) to verify generic schema.
- **Infrastructure**: Created `.venv` (Python 3.11) using `uv`. Fixed `pyproject.toml` syntax.
- **Testing**: Added `tests/infrastructure/test_db_scripts.py` and `scripts/run_tests.sh`. Verified all tests pass.
- **Task S2 (Shared Library Setup)**: Created `common/kafka.py` and `common/db.py` with tests. Installed project dependencies.
- **Task A1 (Synthetic Generator)**: Created `services/synthetic_generator` with `generator.py` and `main.py`. Implemented normal/leak logic and added tests.

## 2025-12-06
- **Task A3 (Improve sensor data realism)**: Enhanced `services/synthetic_generator/generator.py` with `SinusoidalSensor` and `DiscreteSensor` classes. Updated `TemperatureSensor`, `HumiditySensor`, `PowerMeterSensor`, `OccupancySensor`, `MotionSensor`, and `ParkingOccupancySensor` to use more realistic generation patterns. Verified with tests.
- **Task B2 (Publish sensor.normalized events)**: Updated `services/ingestion/main.py` to publish validated events to `sensor.normalized` topic. Updated tests to verify producer behavior.
- **Task C3 (Dockerize anomaly-service)**: Created `services/anomaly/Dockerfile` and updated `docker-compose.yml`.
- **Task C4 (Implement State Persistence for EWMA)**: Implemented state persistence in `EWMADetector` using TimescaleDB. Added `DetectorState` model and updated `main.py` to manage DB sessions. Added tests for persistence.
- **Task D1 & D2 (Alert Service)**: Implemented `alert-service` to consume anomalies, create alerts in Postgres, and publish `alerts.created` events. Added tests.
- **Task I1 (Dockerize all M1 services)**: Created Dockerfiles for `synthetic-generator`, `ingestion-service`, and `alert-service`. Updated `docker-compose.yml` to include all services. Added `tests/infrastructure/test_docker.py` to validate Docker configuration.

## 2025-12-07
- **Task F1 (Telegram Service)**: Implemented `telegram-service` to consume `alerts.created` and send notifications for HIGH severity alerts. Added database lookup for users and fallback to `TEST_TELEGRAM_CHAT_ID`. Dockerized the service and added tests.

## 2025-12-09
- **Task T1-T4 (ThingsBoard Bridge)**: Implemented `thingsboard-bridge` service to forward telemetry, create alarms, and sync AI insights to ThingsBoard. Dockerized the service.
- **Task TB1 (Add ThingsBoard to docker-compose)**: Added ThingsBoard CE service to `docker-compose.yml` with Postgres backend.

## 2025-12-12
- **Task T5 (Sync alert status updates to ThingsBoard)**: Implemented `process_alert_updates` in `thingsboard-bridge` to consume `alerts.updated` events and update ThingsBoard alarms. Added `get_alert_details` to fetch metadata from DB. Added tests.
- **Task TB2-TB4 (ThingsBoard Setup)**: Created `scripts/setup_thingsboard.py` to automate the creation of Device Profiles (Plumbing, HVAC, Electrical) and Dashboards (Alarm Triage, Alert Detail) via ThingsBoard REST API.
- **Task TB5 (Configure demo mode trigger)**: Extended `scripts/setup_thingsboard.py` to create a "PDM Root Rule Chain" that intercepts `startDemo` RPC commands and calls the `synthetic-generator` API.

## 2025-12-13
- **Fix Kafka Startup Issue**: Added retry logic with exponential backoff to `common/kafka.py` (`_wait_for_kafka` function). Services now wait for Kafka to be ready before attempting to connect.
- **Add Docker Healthchecks**: Updated `docker-compose.yml` with healthchecks for Kafka, Postgres, TimescaleDB, and w. Updated `depends_on` with `condition: service_healthy` for proper startup ordering.
- **Fix AI Insight Service**: Fixed SQLAlchemy `DetachedInstanceError` by extracting ORM data to dicts within the session context before passing to the generator.
- **End-to-End Verification**: Successfully verified the full M1 pipeline (`synthetic-generator` → `ingestion-service` → `anomaly-service` → `alert-service` → `ai-insight-service` → `thingsboard-bridge` → ThingsBoard). Confirmed alerts and insights are persisted in Postgres and telemetry/alarms are propagated to ThingsBoard.

## 2025-12-17
- **Task TB6 (Configure Notification Rule Chains)**: Updated `scripts/setup_thingsboard.py` to configure ThingsBoard Notification Center. Created "Critical Alarm Mobile" template and "Critical Alarm Rule" to send mobile push notifications to Tenant Administrators for critical alarms. Replaced Telegram service with ThingsBoard Mobile App notifications. Added unit tests in `tests/infrastructure/test_setup_thingsboard.py`.

