---
type: finding
domain: engineering
tags: ["tech-stack", "build-vs-buy", "single-vps", "openremote", "adr-0001", "kubernetes", "licensing", "rejected"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["https://github.com/openremote/openremote/blob/master/docker-compose.yml", "https://github.com/openremote/openremote/blob/master/profile/deploy.yml", "https://github.com/openremote/postgresql", "https://forum.openremote.io/t/what-are-openremote-linux-server-requirements/732", "https://openremote.io/open-source/", "https://openremote.io/product/", "https://openremote.io/how-to-pick-the-best-open-source-iot-platform-avoiding-pitfalls/", "https://github.com/openremote/openremote/releases/tag/1.22.0", "https://github.com/openremote/openremote"]
---

# OpenRemote as a FastAPI Backend Replacement

## Current state

Pulse v0.1 runs a custom FastAPI monolith + React/TS PWA + PostgreSQL/TimescaleDB + Caddy, docker-compose, single 8GB tailnet-only VPS, no broker, in-process APScheduler dispatch, deterministic rule engine + rolling-regression forecaster. OpenRemote was evaluated as a **wholesale backend replacement**, not a bolt-on library.

## Constrained pick (fits the 8GB VPS)

OpenRemote's own docker-compose profile (proxy + postgresql[PostGIS+TimescaleDB] + keycloak + manager) — a **marginal, not comfortable, fit, and only as an addition, not a replacement.**

The compose file sets no `mem_limit`/`deploy.resources.limits` ([docker-compose.yml](https://github.com/openremote/openremote/blob/master/docker-compose.yml)); `profile/deploy.yml` only caps Postgres (`OR_DB_RAM` default 512M, `shm_size` 156mb) and leaves Keycloak/Manager `JAVA_OPTS` empty — i.e. JVM-default (uncapped) heap for two Java processes. OpenRemote's own forum has no documented minimum: devs report test loads (~100 nodes) on a 2GB/2vCPU EC2 t3a.small or a 2GB Linode, one user reports a crash at 2GB, and the team states "we still are not sure what absolute minimum would be" ([forum thread](https://forum.openremote.io/t/what-are-openremote-linux-server-requirements/732)). Squeezed onto Pulse's 8GB box with explicit heap/`OR_DB_RAM` caps it can probably run, but it **duplicates rather than replaces** Pulse's stack: a second reverse proxy alongside Caddy, and a second Postgres/TimescaleDB instance alongside Pulse's own — directly against the "single monolith, no duplicated infra" shape Pulse already committed to.

## Unconstrained pick (best-in-class regardless of footprint)

Same tool, different deployment mode: OpenRemote Manager on **Kubernetes/Helm** with Keycloak and Postgres/TimescaleDB run as separate HA services (or OpenRemote's own paid managed-hosting offering, no public pricing found). The 1.22.0 release notes add support for "custom logging configuration via values files/ConfigMap for Kubernetes deployments" — i.e. a Helm/K8s deployment mode is OpenRemote's own path to "best-in-class regardless of footprint." **That is precisely the infrastructure pattern CLAUDE.md records as already tried and explicitly rejected for Pulse** (Kafka + Kafka Connect + Schema Registry + ThingsBoard + TimescaleDB on GKE/Kubernetes — never fully wired end-to-end, didn't fit a single-VPS budget). Nothing about Pulse's current scope (one bank-branch-network pilot, PRD AU-2026-054) has changed to justify revisiting that shape now, so per CLAUDE.md's hard constraint this is **not presented as a usable recommendation**, only as what "unconstrained" would technically mean for this tool.

## Migration cost

**High.** (1) Full re-platforming: Pulse's PdM domain model would need to be re-expressed inside OpenRemote's generic Asset/Attribute/Agent model and Flyway-migrated schema, through Keycloak realms/RBAC instead of Pulse's own auth. (2) **No equivalent for Pulse's core differentiator**: OpenRemote's rule engine supports when-then/flow/Groovy rules (JavaScript rules were just demoted to "legacy and unsupported" in 1.22.0) but has no built-in rolling-regression trend forecaster — would need a custom Java/Groovy Manager extension or an external service bolted on via API. (3) Hebrew LLM narration would need rewiring as an external API/webhook consumer. (4) **Licensing**: OpenRemote is AGPLv3 — software "combining… with additional software, which interacts closely with OpenRemote" must release that software's source under AGPLv3 too, unless a paid commercial license is purchased ([openremote.io/open-source/](https://openremote.io/open-source/)). For a commercial product demoed/sold to a bank client, this forces a choice between open-sourcing Pulse's PdM logic or paying for an undisclosed commercial license. (5) New ops surface: a second Postgres/TimescaleDB instance and a full Keycloak IAM system to operate/patch (recent CVE-2026-57168 IDOR and CVE-2026-54640 XXE fixes show active — and ongoing — patch burden). (6) Sunk cost: Pulse's v0.1 stack is already decided and working.

## Recommendation — why this succeeds/fails now vs. the prior rejected attempt

**Not applicable / stay custom.** OpenRemote is mature and genuinely open-source, with a real technical strength Pulse could reuse conceptually (its Postgres image already bundles PostGIS+TimescaleDB), but it solves a different problem: generic multi-protocol device onboarding, asset modeling, and multi-tenant IAM — not PdM-domain fault detection or health scoring, closer in shape to ThingsBoard than to Honeywell Forge PdM or Siemens Building X. Adopting it means **(a)** duplicate infrastructure on the same 8GB VPS Pulse deliberately kept minimal, **(b)** AGPLv3 licensing exposure with no public commercial-license price, and **(c)** its own "do it properly" mode is Kubernetes-shaped — the exact pattern ADR 0001 already rejected, with no changed circumstance to justify revisiting it. Trigger to reconsider: only if Pulse's product scope pivots to become generic multi-vendor/multi-protocol BMS integration middleware serving many buildings' heterogeneous device onboarding and multi-tenant IAM at a scale where hand-rolling those becomes the bottleneck, not the PdM analytics layer. Nothing in PRD AU-2026-054 points that way today.

## Sources

- https://github.com/openremote/openremote/blob/master/docker-compose.yml
- https://github.com/openremote/openremote/blob/master/profile/deploy.yml
- https://github.com/openremote/postgresql
- https://forum.openremote.io/t/what-are-openremote-linux-server-requirements/732
- https://openremote.io/open-source/
- https://openremote.io/product/
- https://openremote.io/how-to-pick-the-best-open-source-iot-platform-avoiding-pitfalls/
- https://github.com/openremote/openremote/releases/tag/1.22.0
- https://github.com/openremote/openremote

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[thingsboard-rejected-again-for-pulses-single-vps-constraint]] [[home-assistant-node-red-for-building-automation]]
