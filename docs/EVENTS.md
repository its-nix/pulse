# PdM PoC — Kafka Events

This document defines the canonical Kafka topics and their payload shapes.

All payloads are JSON objects encoded as UTF-8.

---

## Topic: sensor.readings

Producer: `synthetic-generator`  
Consumer: `ingestion-service`

Example payload:

```json
{
  "timestamp": "2025-12-01T10:00:00Z",
  "sensorId": "LEAK_SENSOR_01",
  "system": "plumbing",
  "value": 0.7,
  "metadata": {
    "floor": 3,
    "location": "Basement pump room"
  }
}
```

## Topic: sensor.normalized

Producer: ingestion-service
Consumers: anomaly-service, thingsboard-bridge

Example payload:
```json

{
  "timestamp": "2025-12-01T10:00:00Z",
  "sensorId": "LEAK_SENSOR_01",
  "system": "plumbing",
  "value": 0.7,
  "metadata": {}
}
```

## Topic: anomalies.detected

Producer: anomaly-service
Consumer: alert-service

Example payload:

```json
{
  "timestamp": "2025-12-01T10:05:00Z",
  "sensorId": "LEAK_SENSOR_01",
  "system": "plumbing",
  "detectionMethod": "ewma_drift",
  "confidence": 0.92,
  "metric": "water_flow",
  "extra": {}
}
```


## Topic: alerts.created

Producer: alert-service
Consumers: ai-insight-service, thingsboard-bridge

Example payload:

```json
{
  "alertId": "f7e3b5c0-9b30-4e2b-9e9a-2d55e07a1234",
  "sensorId": "LEAK_SENSOR_01",
  "system": "plumbing",
  "floor": 3,
  "location": "Basement pump room",
  "severity": "HIGH",
  "priorityScore": 0.92,
  "message": "Possible slow water leak (flow above normal baseline).",
  "recommendedAction": "Inspect leak zone and close valve if leak is confirmed.",
  "status": "NEW",
  "detectionMethod": "ewma_drift",
  "timestamp": "2025-12-01T10:05:00Z",
  "lastUpdatedAt": "2025-12-01T10:05:00Z"
}
```

## Topic: alerts.updated

Producer: alert-service
Consumers: thingsboard-bridge (alarm status sync), others

Example payload:
```json
{
  "alertId": "f7e3b5c0-9b30-4e2b-9e9a-2d55e07a1234",
  "status": "ACKNOWLEDGED",
  "lastUpdatedAt": "2025-12-01T10:10:00Z"
}
```


## Topic: insights.generated

Producer: ai-insight-service  
Consumers: thingsboard-bridge

Example payload:

```json
{
  "alertId": "f7e3b5c0-9b30-4e2b-9e9a-2d55e07a1234",
  "sensorId": "LEAK_SENSOR_01",
  "summary": "Water flow ...",
  "likelyCause": "Possible slow water leak or valve left partially open.",
  "recommendedAction": "Inspect leak zone and close valve if leak is confirmed.",
  "severityRationale": "High severity due to potential water damage and waste.",
  "confidenceExplanation": "Confidence 0.92 based on EWMA drift above threshold.",
  "generatedAt": "2025-12-01T10:06:00Z"
}
```

