---
type: decision
domain: engineering
tags: ["tech-stack", "decision", "single-vps", "adr-0001", "adr-0002", "build-vs-buy", "synthesis"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["docs/adr/0001-live-cloud-demo-on-single-vps.md", "docs/adr/0002-deterministic-prediction-engine.md"]
---

# Pulse Tech-Stack Recommendations vs Open-Source Alternatives

## Purpose

This note synthesizes eight component-level build-vs-buy evaluations (each its own atomic note) into one table, so the team can see every infra/tool decision for Pulse's single-8GB-VPS architecture in one place. It also names Pulse's four BMS-incumbent and four PdM/NILM-specialist competitors reviewed in parallel, since several of these tooling choices exist specifically to preserve the auditability story that differentiates Pulse from them (see the sibling vendor-research notes, tagged `vendor-research`).

## Component-by-component recommendations

| Component | Current state | Constrained pick (fits 8GB VPS) | Recommendation | Trigger to revisit |
|---|---|---|---|---|
| **Device/rule-engine platform** ([[thingsboard-rejected-again-for-pulses-single-vps-constraint]]) | No equivalent; custom FastAPI monolith | Stay custom, no ThingsBoard | **DEFER** — resource math unchanged since ADR 0001's rejection | Multi-site/multi-tenant SaaS pivot **and** willingness to provision dedicated multi-node infra |
| **Generic IoT/BMS backend** ([[openremote-as-a-fastapi-backend-replacement]]) | No equivalent; custom FastAPI monolith | Stay custom (OpenRemote's own compose is a marginal, duplicate-infra fit at best) | **NOT APPLICABLE** — duplicate infra + AGPLv3 exposure + K8s-shaped "proper" mode | Pivot to generic multi-vendor/multi-protocol BMS integration middleware at scale |
| **Home/BMS automation hub** ([[home-assistant-node-red-for-building-automation]]) | No equivalent | Stay custom; Node-RED alone only as optional glue | **NOT APPLICABLE** as platform replacement (no official BACnet, entity/recorder-DB duplication) | Hand-writing protocol adapters becomes the bottleneck (ingestion layer only, never prediction/alerting) |
| **Time-series database** ([[timescaledb-vs-influxdb-for-pulse]]) | Decided: PostgreSQL/TimescaleDB | TimescaleDB (current stack) | **SETTLED / no change** — TimescaleDB wins on technical merits, not just cost | Track 2 NILM raw waveform ingestion characteristics exceed tuned hypertable capacity (benchmark first) |
| **Ops dashboarding** ([[grafana-vs-custom-ops-dashboard]]) | None exists today | Grafana OSS, single container, built-in Postgres/TimescaleDB data source | **ADOPT NOW** — near-zero cost (~250MB RAM), real payoff for a client-demo system | Prometheus+node-exporter only once an incident needs host/container-level visibility Postgres data can't provide |
| **MQTT ingestion broker** ([[mqtt-broker-choice-mosquitto-vs-emqx]]) | None exists; direct DB writes | Mosquitto (few MB footprint) | **DEFER** — not needed until Track 2 NILM sensors publish over MQTT | Multi-node broker clustering/HA or throughput fan-in beyond one VPS (then budget EMQX's BSL 1.1 commercial-clustering cost) |
| **Alerting/rules engine** ([[alerting-rules-engine-off-the-shelf-vs-custom]]) | Decided: custom deterministic engine (ADR 0002) | Stay custom; ZEN Engine (pip-installable) as the only off-the-shelf option that clears the bar | **STAY CUSTOM** — auditability already met at zero infra cost | National-manager persona needs visual rule authoring, or ruleset complexity outgrows hand-rolled Python if/else |
| **NILM toolkit** ([[nilmtk-nilmtk-contrib-for-track-2-nilm]]) | None exists; Track 2 not started | NILMTK core + nilmtk-contrib `classical` extra, isolated Python 3.11 container | **DEFER** — adopt at Track 2 kickoff (~6 months out); never install `torch` extra on the production VPS | Track 2 NILM work formally kicks off and an algorithm family is chosen |

## Pattern across all eight

Every "defer" or "not applicable" verdict above rests on the same underlying test, applied consistently: **does this tool require a second service/runtime/queue to operate, and does its own documented "do it properly" deployment mode look like the Kafka+ThingsBoard+Kubernetes shape ADR 0001 already rejected?** ThingsBoard, OpenRemote, and (implicitly) EMQX's clustering mode all fail that test today. Only Grafana (a single stateless container reading existing data, no new pipeline) clears the bar for immediate adoption; everything else is either already correctly decided (TimescaleDB, the custom rule engine) or is being deliberately deferred to a real future trigger rather than spec'd out prematurely.

## Sources

- docs/adr/0001-live-cloud-demo-on-single-vps.md
- docs/adr/0002-deterministic-prediction-engine.md
- See individual component notes (linked above) for full per-tool source lists.

Related: [[competitor-and-tech-stack-research-executive-summary]] [[thingsboard-rejected-again-for-pulses-single-vps-constraint]] [[openremote-as-a-fastapi-backend-replacement]] [[home-assistant-node-red-for-building-automation]] [[timescaledb-vs-influxdb-for-pulse]] [[grafana-vs-custom-ops-dashboard]] [[mqtt-broker-choice-mosquitto-vs-emqx]] [[alerting-rules-engine-off-the-shelf-vs-custom]] [[nilmtk-nilmtk-contrib-for-track-2-nilm]]
