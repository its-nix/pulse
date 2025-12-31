# Service: ai-insight-service

## Responsibility

Generate higher-level explanatory insights for alerts and store them for use by ThingsBoard (via the bridge service).

## Milestone M1 Scope

Generate template-based insights for leak-related alerts (no external LLM).

Behaviors:

- Consume `alerts.created` from Kafka.
- For each alert:

  - Optionally query:
    - Postgres `alerts` and `sensors`.
    - TimescaleDB `raw_readings` and `anomalies` (for recent values).
  - Construct a deterministic insight object:

    - `summary`:
      - Must mention `sensorId`, `system` (plumbing), and that flow is above normal baseline.
      - Example:  
        `"Water flow at Basement pump room (LEAK_SENSOR_01, plumbing) has been persistently above its normal off-hours baseline."`

    - `likelyCause`:
      - One sentence.
      - Example: `"Possible slow water leak or valve left partially open."`

    - `recommendedAction`:
      - Copy from `alert.recommendedAction`.

    - `severityRationale`:
      - Explanation of why severity is HIGH.
      - Example: `"High severity due to potential water damage and water waste if the leak is not handled promptly."`

    - `confidenceExplanation`:
      - Include numeric confidence and mention EWMA.
      - Example: `"Confidence 0.92 based on EWMA drift above threshold for 3 consecutive readings."`

- Persist insight to Postgres `alert_insights` and publish an `insights.generated` event consumed by `thingsboard-bridge` to update device attributes.

Interfaces:

- Input:
  - Kafka topic: `alerts.created`.
- Output:
  - Postgres: `alert_insights`.

No external LLM calls in M1; everything is template-based.
