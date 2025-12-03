# Service: ingestion-service

## Responsibility

Consume raw sensor readings from Kafka, validate and normalize them, store them in TimescaleDB, and publish normalized events.

## Milestone M1 Scope

Scope:

- Consume messages for `LEAK_SENSOR_01` from `sensor.readings`.
- Write all valid readings to TimescaleDB table `raw_readings`.
- Publish normalized messages to `sensor.normalized`.

Behaviors:

- Validate incoming messages:
  - Required fields: `timestamp`, `sensorId`, `system`, `value`.
  - `timestamp` must be a valid ISO datetime string.
  - `value` must be numeric.
- Normalize:
  - Ensure timestamp is UTC.
  - (No DB enrichment in M1 — ingestion is "dumb").
- Persist:
  - Insert into `raw_readings(timestamp, sensor_id, system, value, metadata)`.
- Forward:
  - Publish normalized message to Kafka topic `sensor.normalized`.

Interfaces:

- Input:
  - Kafka topic: `sensor.readings`.
- Output:
  - TimescaleDB: `raw_readings`.
  - Kafka topic: `sensor.normalized`.

Error Handling:

- Invalid messages:
  - Log error with reason.
  - Skip message; do not crash the consumer.