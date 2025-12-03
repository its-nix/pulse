# PdM PoC — Text Architecture Diagram

```text
                      ┌────────────────────────────┐
                      │      ThingsBoard UI        │
                      │   (later milestone)        │
                      └────────────┬───────────────┘
                                   ▲
                                   │ REST/MQTT (telemetry, alarms)
                                   │
                         ┌─────────┴─────────┐
                         │ thingsboard-bridge│ (later milestone)
                         └─────────┬─────────┘
                                   │
                                   │
                   KAFKA CLUSTER (event bus)
   ┌───────────────────────────────────────────────────────────────┐
   │ topics:                                                       │
   │   - sensor.readings                                           │
   │   - sensor.normalized                                         │
   │   - anomalies.detected                                        │
   │   - alerts.created                                            │
   │   - alerts.updated                                            │
   └───────────────────────────────────────────────────────────────┘
          ▲                 ▲                  ▲              ▲
          │                 │                  │              │
          │                 │                  │              │
┌─────────┴────────┐ ┌──────┴─────────┐ ┌──────┴─────────┐ ┌──┴─────────────┐
│ synthetic-       │ │ ingestion-     │ │ anomaly-      │ │ alert-service   │
│ generator        │ │ service        │ │ service       │ │                 │
│  - generates     │ │  - read        │ │  - read       │ │  - read         │
│    sensor data   │ │    sensor.readings │ sensor.normalized│ anomalies.detected│
│  - publish to    │ │  - write       │ │  - detect     │ │  - score,        │
│    sensor.readings││    raw_readings│ │    anomalies   │ │    persist alerts│
└─────────┬────────┘ │  - publish     │ │  - write      │ │  - publish       │
          │          │    sensor.normalized│ anomalies DB │ │    alerts.created│
          │          └───────────┬────┘ └──────┬─────────┘ └──────────┬──────┘
          │                      │             │                      │
          │                      │             │                      │
          │                      │             │                      │
          │                 ┌────┴────┐   ┌────┴────┐           ┌─────┴──────┐
          │                 │Timescale│   │ Postgres│           │ Kafka      │
          │                 │ DB      │   │ DB      │           │ (alerts.*) │
          │                 │(raw,anom)   │(alerts, │           └────────────┘
          │                 └────┬────┘   │ users,  │
          │                      │        │ insights│
          │                      │        └────┬────┘
          │                      │             │
          │                      │             │
          │                      │      ┌──────┴──────────┐
          │                      │      │ ai-insight-     │
          │                      │      │ service         │
          │                      │      │  - read alerts  │
          │                      │      │  - read history │
          │                      │      │  - write        │
          │                      │      │    alert_insights
          │                      │      └──────┬──────────┘
          │                      │             │
          │                      │             │
          │                      │   ┌─────────┴─────────┐
          │                      │   │ telegram-service  │
          │                      │   │  - consume        │
          │                      │   │    alerts.created │
          │                      │   │  - send Telegram  │
          │                      │   └─────────┬─────────┘
          │                      │             │
          │                      │             │
          │                ┌─────┴─────────────┴─────┐
          │                │     dashboard-api       │
          │                │  - HTTP/WebSocket API   │
          │                │  - read Postgres &      │
          │                │    Timescale            │
          │                └──────────┬──────────────┘
          │                           │
          │                           │ HTTP/WebSocket
          │                           ▼
                         ┌────────────────────────────┐
                         │        Web UI (React)      │
                         └────────────────────────────┘