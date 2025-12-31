# PdM PoC — Text Architecture Diagram

```text
                      ┌────────────────────────────┐
                      │      ThingsBoard UI        │
                      │ (primary operator surface) │
                      └────────────┬───────────────┘
                                   ▲
                                   │ REST (telemetry, alarms, attributes)
                                   │
                         ┌─────────┴─────────┐
                         │ thingsboard-bridge│
                         └─────────┬─────────┘
                                   │
                                   │
                   KAFKA CLUSTER (event bus)
   ┌───────────────────────────────────────────────────────────────┐
   │ topics:                                                       │
   │   - sensor.readings                                           │
   │   - sensor.normalized                                         │
   │   - anomalies.detected                                        │
   │   - alerts.created / alerts.updated                           │
   │   - insights.generated                                        │
   └───────────────────────────────────────────────────────────────┘
          ▲                 ▲                  ▲              ▲
          │                 │                  │              │
┌─────────┴────────┐ ┌──────┴─────────┐ ┌──────┴─────────┐ ┌──┴─────────────┐
│ synthetic-       │ │ ingestion-     │ │ anomaly-      │ │ alert-service   │
│ generator        │ │ service        │ │ service       │ │                 │
│  - multi-sensor  │ │  - read        │ │  - read       │ │  - read         │
│    demo streams  │ │    sensor.readings │ sensor.normalized│ anomalies.detected│
│  - publish to    │ │  - write       │ │  - detect     │ │  - score,        │
│    sensor.readings││    raw_readings│ │    anomalies   │ │    persist alerts│
└─────────┬────────┘ │  - publish     │ │  - write      │ │  - publish       │
          │          │    sensor.normalized│ anomalies DB │ │    alerts.created│
          │          └───────────┬────┘ └──────┬─────────┘ └──────────┬──────┘
          │                      │             │                      │
          │                      │             │                      │
          │                 ┌────┴────┐   ┌────┴────┐           ┌─────┴──────┐
          │                 │Timescale│   │ Postgres│           │ telegram   │
          │                 │ DB      │   │ DB      │           │ service    │
          │                 │(raw,anom)   │(alerts, │           │(alerts.created)
          │                 └────┬────┘   │ insights│           └────────────┘
          │                      │        └────┬────┘
          │                      │             │
          │                      │      ┌──────┴──────────┐
          │                      │      │ ai-insight-     │
          │                      │      │ service         │
          │                      │      │  - read alerts  │
          │                      │      │  - read history │
          │                      │      │  - write insights│
          │                      │      └──────┬──────────┘
          │                      │             │
          │                      │             │
          ▼                      ▼             │
   thingsboard-bridge consumes telemetry, alerts, insights, ensures
   devices/alarms/attributes exist in ThingsBoard for visualization.
```
