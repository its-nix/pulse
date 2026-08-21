---
type: finding
domain: engineering
tags: ["tech-stack", "build-vs-buy", "single-vps", "mosquitto", "emqx", "mqtt", "broker", "nilm-track2", "defer"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["https://mosquitto.org/", "https://mosquitto.org/documentation/", "https://mosquitto.org/man/mosquitto-conf-5.html", "https://docs.emqx.com/en/emqx-ecp/latest/system_admin/resource_config.html", "https://docs.emqx.com/en/emqx/latest/performance/performance-reference.html", "https://github.com/emqx/emqx", "https://hub.docker.com/_/emqx", "https://www.emqx.com/en/content/license-faq", "https://github.com/emqx/emqx/discussions/15163"]
---

# MQTT Broker Choice: Mosquitto vs EMQX

## Current state

Pulse currently has **no message broker** — sensor/telemetry data flows via direct DB writes and in-process dispatch (APScheduler), a deliberate choice made when Kafka/ThingsBoard/K8s was rejected as oversized for a single 8GB VPS demo (ADR 0001). This evaluation is for **when** a broker becomes needed — i.e. when Track 2 NILM hardware sensors start publishing telemetry over MQTT — not for adding one to the current demo.

## Constrained pick (fits the 8GB VPS)

**Eclipse Mosquitto** (open source, EPL/EDL). Mosquitto's own site states it is "lightweight and is suitable for use on all devices from low power single board computers to full servers" ([mosquitto.org](https://mosquitto.org/)) — idle/operating footprint is commonly a few MB, written in C with no VM overhead. This is the only broker of the two that comfortably shares an 8GB VPS with the existing FastAPI + PostgreSQL/TimescaleDB + Caddy stack without meaningfully competing for RAM. By contrast, EMQX's own documented minimum for a single node is **1 CPU core/1GiB RAM/512MiB disk** ([EMQX resource-settings docs](https://docs.emqx.com/en/emqx-ecp/latest/system_admin/resource_config.html)), and EMQX's own performance benchmarks run on 4 vCPU/8GiB nodes — i.e. EMQX is sized to consume a meaningful fraction of the whole VPS by itself, on top of TimescaleDB, which is itself memory-hungry. Mosquitto also has no built-in dashboard, rule engine, or multi-protocol connector surface to secure/operate — it does one job (pub/sub over MQTT) and pairs naturally with a small Python (`paho-mqtt`) subscriber that writes rows into TimescaleDB, matching Pulse's existing "small, auditable, in-process" architecture philosophy rather than introducing a new platform-shaped dependency.

## Unconstrained pick (best-in-class regardless of footprint)

**EMQX** (single-node, BSL 1.1). Built on Erlang/OTP, EMQX's own README claims "masterless clustering for high availability and fault tolerance" and the ability to "connect 100M+ of concurrent MQTT clients with a single cluster" — architecturally a different class from Mosquitto's single-threaded, single-process design (Mosquitto's only broker-to-broker primitive is "bridge," a one-way/two-way topic-forwarding link, not a true cluster with shared state or automatic failover). EMQX also ships a built-in web dashboard (port 18083) and a data-integration/rule-engine layer, useful if NILM sensor fleets ever need horizontal scale-out or operational visibility beyond a bespoke subscriber script. **Important caveat**: as of EMQX 5.9.0, EMQX moved to a single Business Source License 1.1 codebase. Single-node production use remains free under an "Additional Use Grant," but **"you cannot connect multiple nodes into a cluster (clustering requires a commercial license)"** ([EMQX license FAQ](https://www.emqx.com/en/content/license-faq); [GitHub discussion](https://github.com/emqx/emqx/discussions/15163)) — the exact clustering/HA capability that is EMQX's main differentiator now requires a paid license. (BSL terms auto-revert to Apache 2.0 four years after each release.) So the "unconstrained, best-in-class" pick's headline capability is gated behind cost unless deployed as a single node, in which case its main advantage over Mosquitto — for Pulse's scale — mostly disappears.

## Migration cost

From the current no-broker state, this is net-new integration either way, not a migration in the usual sense. **Mosquitto**: Low — one lightweight docker-compose service, a `mosquitto.conf` (listeners, TLS, auth), and a small Python `paho-mqtt` subscriber writing into TimescaleDB; natural extension of the existing in-process-dispatch philosophy, no new runtime paradigm. **EMQX**: Medium — also one new docker-compose service, but its footprint (1GiB+ minimum, more under load) competes for headroom on an already-loaded 8GB VPS; it introduces an Erlang/OTP runtime the team has no existing operational familiarity with; its built-in rule-engine/dashboard is more capability than a simple MQTT-to-TimescaleDB ingest path needs, and — per Pulse's hard constraint that predictions must be deterministic and auditable — an EMQX-side "rule engine" doing message transformation is a second, broker-embedded logic layer that risks blurring where decision logic actually lives; BSL 1.1 terms need ongoing tracking since any future move to multi-node clustering triggers a commercial-license requirement.

## Recommendation — infra-shape note

**DEFER, with a clear trigger.** Not applicable to the current demo (no broker exists and none is needed for direct DB writes today). When Track 2 NILM hardware ships and real sensors need to publish telemetry, **start with Mosquitto** — it fits the single-8GB-VPS budget essentially for free, matches Pulse's existing minimal/auditable in-process-dispatch pattern, and its lack of a built-in rule-engine keeps decision logic where it belongs (the deterministic engine, not the broker). Reconsider EMQX specifically only if/when Pulse needs true multi-node broker clustering/HA or very high connection/throughput fan-in beyond a single VPS's capacity — e.g. a multi-building/portfolio-scale rollout, not a single-branch demo — and budget for EMQX's BSL 1.1 commercial-clustering cost as part of that decision, not as a surprise. **Note for the record**: unlike the ThingsBoard and Alerting-Engine notes, this recommendation does not explicitly cross-reference ADR 0001 by name in its rationale — it independently arrives at "don't add broker infrastructure now, and the heavier option (EMQX) trades footprint for a paid clustering wall" for the same underlying reason (don't reproduce a platform-shaped dependency on a single-VPS budget), but should be read alongside ADR 0001's Kafka rejection rather than as a standalone judgment, since a message broker is exactly the infrastructure category ADR 0001 ruled out for the current phase.

## Sources

- https://mosquitto.org/
- https://mosquitto.org/documentation/
- https://mosquitto.org/man/mosquitto-conf-5.html
- https://docs.emqx.com/en/emqx-ecp/latest/system_admin/resource_config.html
- https://docs.emqx.com/en/emqx/latest/performance/performance-reference.html
- https://github.com/emqx/emqx
- https://hub.docker.com/_/emqx
- https://www.emqx.com/en/content/license-faq
- https://github.com/emqx/emqx/discussions/15163

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[nilmtk-nilmtk-contrib-for-track-2-nilm]] [[thingsboard-rejected-again-for-pulses-single-vps-constraint]]
