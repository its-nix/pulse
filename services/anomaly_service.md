# Service: anomaly-service

## Responsibility

Consume normalized sensor readings, apply anomaly detection, and emit anomaly events.

## Milestone M1 Scope

Implement EWMA drift detection for `LEAK_SENSOR_01`.

EWMA parameters for M1:

- `alpha` (λ): 0.3
- `drift_threshold`: `ewma - baseline > 1.0`
- `consecutive_required`: 3 samples above threshold

Definitions:

- `baseline`: initial EWMA computed over a configurable warm-up window, or simply the first few normal readings (for M1, can be the first value).
- An anomaly is detected when the EWMA exceeds the baseline by more than `drift_threshold` for at least `consecutive_required` consecutive readings.

Behaviors:

- Consume `sensor.normalized` events from Kafka.
- Maintain EWMA state per sensor.
- When condition is met for `LEAK_SENSOR_01`:
  - Record an anomaly row in TimescaleDB `anomalies`:
    - `timestamp`, `sensor_id`, `system`, `detection_method='ewma_drift'`, `confidence`, `metric='water_flow'`, `extra`.
  - Publish `anomalies.detected` event with fields from `docs/EVENTS.md`.

Interfaces:

- Input:
  - Kafka topic: `sensor.normalized`.
- Output:
  - TimescaleDB: `anomalies`.
  - Kafka topic: `anomalies.detected`.

Confidence Calculation (M1 suggestion):

- `confidence` can be a simple function of how far above threshold the EWMA is, capped at 1.0.
  - Example: `confidence = min(1.0, 0.5 + (ewma - baseline) / 2.0)`.

Future milestones:

- Add Isolation Forest for multivariate HVAC anomalies.
- Add stuck-sensor detection logic.