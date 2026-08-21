---
type: finding
domain: engineering
tags: ["tech-stack", "build-vs-buy", "single-vps", "thingsboard", "adr-0001", "rejected"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["https://thingsboard.io/docs/installation/docker/", "https://thingsboard.io/docs/user-guide/install/docker/", "https://github.com/thingsboard/thingsboard/blob/master/docker/docker-compose.yml", "https://github.com/thingsboard/thingsboard/blob/master/docker/docker-compose.postgres.yml", "https://github.com/thingsboard/thingsboard/releases", "docs/adr/0001-live-cloud-demo-on-single-vps.md"]
---

# ThingsBoard Rejected Again for Pulse's Single-VPS Constraint

## Current state

ThingsBoard was the exact centerpiece of Pulse's **prior rejected implementation** (Kafka + Kafka Connect + Schema Registry + ThingsBoard + TimescaleDB on GKE/Kubernetes, per `docs/adr/0001-live-cloud-demo-on-single-vps.md`), rejected because it was never fully wired end-to-end and didn't fit a single-VPS budget. Re-checked the official 2026 docs for what changed: **nothing material.**

ThingsBoard CE's own hardware-requirements table ([thingsboard.io/docs/installation/docker/](https://thingsboard.io/docs/installation/docker/)) still states: Development/PoC = 1 core/4GB (ThingsBoard + PostgreSQL only, in-memory queue, explicitly "not recommended for production or multi-node deployments"); Production (small) = 2 cores/8GB (adds Kafka); Production (recommended) = 4+ cores/16+GB (adds Kafka + Cassandra). The reference `docker/docker-compose.yml` in the ThingsBoard GitHub repo defines **18 services** — zookeeper, 2x tb-core, 2x tb-rule-engine, 2x each transport (mqtt/http/coap/lwm2m/snmp), 2x web-ui, 2x vc-executor, haproxy — confirming ThingsBoard's own reference architecture is inherently multi-container/cluster-shaped, not a lightweight single binary. The latest GitHub releases (4.3.1.x line) show no reduced-footprint or lightweight-mode initiative.

## Constrained pick (fits the 8GB VPS)

**Stay custom — do not add ThingsBoard.** Even ThingsBoard's best-case "Development/PoC" tier (1 core/4GB, in-memory queue, no Kafka) would need to be squeezed alongside the FastAPI monolith, PostgreSQL/TimescaleDB (already RAM-hungry with hypertables/continuous aggregates), Caddy, and OS overhead on the **same** 8GB box — leaving well under half the machine for everything Pulse already runs, with zero headroom for the "small production" 8GB tier ThingsBoard itself recommends once durability (Kafka) is needed. There is no ThingsBoard deployment mode, official or documented, sized to coexist with an existing application stack on 8GB total.

## Unconstrained pick (best-in-class regardless of footprint)

ThingsBoard (CE or PE), run as its **documented production cluster**: 4+ cores/16+GB RAM, Kafka + Cassandra (or Postgres for smaller multi-tenant scale), on dedicated multi-node infrastructure — essentially the prior implementation's shape, done properly and fully wired. Its rule-chain engine is genuinely deterministic/visual, compatible with Pulse's "auditable, not black-box" constraint, and brings mature device provisioning, multi-tenancy, and dashboarding Pulse's monolith lacks out of the box. Constrained and unconstrained picks are the **same tool at incompatible deployment scales.**

## Migration cost

**High.** Not "add a dependency" but a platform replacement: re-model Pulse's data (devices, HVAC/electrical/UPS assets, telemetry) into ThingsBoard's device/attribute/telemetry model; rewrite the deterministic Python rule engine as ThingsBoard rule chains (re-implementing and re-validating every auditable rule in a new engine, for a client-facing PdM product where auditability is a hard contractual-feel constraint); stand up Kafka + Zookeeper + (Cassandra or clustered Postgres) + HAProxy + multiple ThingsBoard node types; move off the single 8GB VPS to genuinely provisioned multi-node infra; re-integrate the Hebrew LLM narration layer and the React/PWA frontend against ThingsBoard's APIs instead of the current FastAPI ones. Same class and scope of effort as the prior attempt, which was abandoned specifically because it was never fully wired end-to-end.

## Recommendation — why this succeeds/fails now vs. the prior rejected attempt

**DEFER, not adopt.** The resource math that sank the prior attempt (Kafka+K8s+ThingsBoard on GKE) is unchanged in 2026: ThingsBoard's own documented minimums still require dedicating 4-16GB+ and, at any durability-conscious tier, Kafka — none of which coexists with the existing FastAPI+TimescaleDB+Caddy stack on one 8GB box. Revisit only if **(a)** Pulse's scope genuinely outgrows a single-bank-branch-network demo into a multi-site/multi-tenant SaaS product with real device-fleet-management needs the custom monolith can no longer cover, **and (b)** the team is willing to provision dedicated multi-node infrastructure (not squeeze it onto the demo VPS) — a genuine budget/infra decision, not an add-on. If that trigger is hit, re-attempt as a small, time-boxed, fully-scoped spike with explicit end-to-end success criteria — the gate the prior attempt lacked.

## Sources

- https://thingsboard.io/docs/installation/docker/
- https://thingsboard.io/docs/user-guide/install/docker/
- https://github.com/thingsboard/thingsboard/blob/master/docker/docker-compose.yml
- https://github.com/thingsboard/thingsboard/blob/master/docker/docker-compose.postgres.yml
- https://github.com/thingsboard/thingsboard/releases
- ADR 0001 (docs/adr/0001-live-cloud-demo-on-single-vps.md)

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[openremote-as-a-fastapi-backend-replacement]] [[alerting-rules-engine-off-the-shelf-vs-custom]]
