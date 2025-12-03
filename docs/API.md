# PdM PoC — Dashboard API

Base URL (dev): `http://localhost:8000`

All responses: JSON  
Auth for PoC: none (or simple API key via header `X-API-Key` if desired).

---

## GET /alerts

Return a paginated list of alerts for the triage view.

Query parameters (optional):

- `severity` — repeatable: CRITICAL|HIGH|MEDIUM|LOW
- `status` — NEW|ACKNOWLEDGED|RESOLVED
- `system` — e.g. plumbing, hvac, electrical
- `page` — default 1
- `pageSize` — default 20, max 100
- `sort` — default `-priorityScore` (options: `-priorityScore`, `timestamp`, `-timestamp`)

Response 200 example:

```json
{
  "items": [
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
  ],
  "page": 1,
  "pageSize": 20,
  "totalItems": 1,
  "totalPages": 1
}
```

## GET /alerts/{alertId}

Return alert detail plus insight, sensor info, trend, and anomalies.

Response 200 example:

```json
{
  "alert": { /* same shape as in /alerts items */ },
  "insight": {
    "alertId": "f7e3b5c0-9b30-4e2b-9e9a-2d55e07a1234",
    "summary": "Water flow at Basement pump room (LEAK_SENSOR_01, plumbing) has been persistently above its normal off-hours baseline.",
    "likelyCause": "Possible slow water leak or valve left partially open.",
    "recommendedAction": "Inspect leak zone and close valve if leak is confirmed.",
    "severityRationale": "High severity due to potential water damage and waste if leak is not handled promptly.",
    "confidenceExplanation": "Confidence 0.92 based on EWMA drift above threshold for 3 consecutive readings.",
    "generatedAt": "2025-12-01T10:06:00Z"
  },
  "sensor": {
    "sensorId": "LEAK_SENSOR_01",
    "system": "plumbing",
    "floor": 3,
    "location": "Basement pump room",
    "metadata": {}
  },
  "trend": {
    "sensorId": "LEAK_SENSOR_01",
    "points": [
      { "timestamp": "2025-12-01T09:55:00Z", "value": 0.5 },
      { "timestamp": "2025-12-01T10:00:00Z", "value": 1.2 }
    ]
  },
  "anomalies": [
    {
      "timestamp": "2025-12-01T10:05:00Z",
      "detectionMethod": "ewma_drift",
      "confidence": 0.92
    }
  ]
}
```

## PATCH /alerts/{alertId}

Update alert status.

Body:

```json
{
  "status": "ACKNOWLEDGED"
}
```

Allowed transitions:
	•	NEW → ACKNOWLEDGED
	•	ACKNOWLEDGED → RESOLVED

Response 200:
```json
{
  "alert": { /* updated alert */ }
}
```

## GET /trends/{sensorId}

Get recent time-series readings for a sensor.

Query parameters:
	•	from — ISO timestamp, optional.
	•	to — ISO timestamp, optional.
	•	maxPoints — integer, optional (default 500).

Response 200:

```json
{
  "sensorId": "LEAK_SENSOR_01",
  "points": [
    { "timestamp": "2025-12-01T09:55:00Z", "value": 0.5 },
    { "timestamp": "2025-12-01T10:00:00Z", "value": 1.2 }
  ]
}
```

## GET /overview

High-level summary for overview widgets.

Response 200:

```json
{
  "totalAlerts": 3,
  "openAlerts": 1,
  "alertCountBySeverity": {
    "CRITICAL": 0,
    "HIGH": 1,
    "MEDIUM": 2,
    "LOW": 0
  },
  "alertCountBySystem": {
    "plumbing": 1,
    "hvac": 0,
    "electrical": 0
  },
  "lastUpdatedAt": "2025-12-01T10:07:00Z"
}
```


## POST /demo/start

Trigger M1 demo sequence.

Body (optional):
```json
{
  "scenario": "m1_leak"
}
```

Response 202:
```json
{
  "scenario": "m1_leak"
}
```


## POST /demo/reset

Reset demo state and stop anomalies.

Response 202:
```json
{
  "status": "reset"
}
```

## GET /health

Basic health check.

Response 200:

```json
{
  "status": "ok",
  "uptimeSeconds": 12345,
  "dependencies": {
    "postgres": "ok",
    "timescale": "ok",
    "kafka": "ok"
  }
}
```