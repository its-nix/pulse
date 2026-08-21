---
type: decision
domain: engineering
tags: ["tech-stack", "decision", "single-vps", "rules-engine", "zen-engine", "drools", "thingsboard", "adr-0001", "adr-0002"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["https://thingsboard.io/docs/user-guide/install/docker/", "https://thingsboard.io/docs/user-guide/rule-engine-2-0/overview/", "https://discourse.nodered.org/t/node-red-minimun-configuration/31416/2", "https://github.com/gorules/zen", "https://gorules.io/open-source", "https://pypi.org/project/zen-engine/", "https://pypi.org/project/durable-rules/", "https://docs.drools.org/latest/drools-docs/drools/KIE/index.html", "docs/adr/0001-live-cloud-demo-on-single-vps.md", "docs/adr/0002-deterministic-prediction-engine.md"]
---

# Alerting/Rules Engine: Off-the-Shelf vs Custom

## Current state

Pulse already ships a custom deterministic rule engine + rolling-regression trend forecaster (`docs/adr/0002-deterministic-prediction-engine.md`, accepted 2026-07-09), running in-process inside the FastAPI monolith with zero extra infrastructure. It implements the PRD §9.2 threshold table verbatim, is tunable per-equipment with audit-logged changes, and every Alert traces to an auditable rule or trend fit. The LLM narrates only, never decides (hard constraint). `docs/adr/0001-live-cloud-demo-on-single-vps.md` explicitly rejects the prior GKE/Kubernetes stack (Kafka + Kafka Connect + Schema Registry + ThingsBoard + TimescaleDB) for not fitting a single-VPS budget and for never being fully wired end-to-end.

## Constrained pick (fits the 8GB VPS)

**Stay with the existing custom in-process rule engine.** If an off-the-shelf component is wanted anyway, the only one that fits is **ZEN Engine** (`gorules/zen`, `pip install zen-engine`) — an embeddable Rust-core library called in-process, no new service/queue/DB, MIT licensed, purely declarative JSON Decision Model (no arbitrary-code execution), microsecond evaluation, actively maintained (PyPI 0.53.0, 2026-03-15).

**Why ThingsBoard (the off-the-shelf rule-chain engine named in the prompt) doesn't clear the bar**: its own Docker install docs state a Dev/PoC profile of 1 core/4GB for "ThingsBoard, PostgreSQL" alone using an in-memory queue explicitly flagged "not recommended for production or multi-node deployments," and a Production(small) profile of 2 cores/8GB with Kafka added — ThingsBoard's minimal non-toy footprint alone equals or exceeds Pulse's entire VPS budget, before FastAPI, React, Postgres/TimescaleDB, and Caddy (already running per ADR 0001) are even counted. **This is the same infra shape (separate platform + message queue) the prior Kafka+ThingsBoard+Kubernetes attempt was rejected for.** Node-RED is lighter (~256-512MB documented minimum) but is a general-purpose flow-automation tool with arbitrary JS "function" nodes and its own separate Node.js service+UI — it doesn't strengthen auditability over the current engine and adds operational surface for no clear gain. ZEN Engine clears the bar because it isn't a platform: it's a library that runs inside the existing Python process, adds effectively zero footprint, and — unlike ThingsBoard/Node-RED/`durable_rules`, all of which allow arbitrary script/callback code in the execution path — structurally cannot execute arbitrary code, arguably a *stronger* auditability guarantee than hand-rolled Python.

## Unconstrained pick (best-in-class regardless of footprint)

**Drools/Red Hat KIE (Business Rules Management System)** if footprint/runtime were not a constraint at all; **ZEN Engine remains best-in-class if "best-in-class" is scoped to "fits Pulse's Python-monolith architecture and auditability requirement"** rather than "most feature-complete BRMS in the industry." Drools is the decades-old Rete-algorithm rule engine (DRL rule language, decision tables, full working-memory audit/explanation trail) that is the traditional gold standard for auditable enterprise business rules — its own docs describe the KIE Execution Server as "designed to have a low footprint… easily deployable on a cloud environment," so the disqualifier for Pulse isn't raw RAM, it's architecture: **KIE Server is a JVM service**, meaning adopting Drools means running a second runtime (Java) and a second stateful service reached over REST from the FastAPI monolith — precisely the "extra service to operate" shape that **ADR 0001's "no message broker, in-process dispatch" decision and the Kafka+ThingsBoard rejection both ruled out**, independent of how much RAM the VPS has. ZEN Engine gets most of the auditability benefit (declarative, no black-box, statically checkable decision model per its v2 exhaustiveness checking) with none of the runtime-mismatch cost, plus a self-hostable open-source visual JDM editor that would let a non-engineer (the PRD's "national manager" persona) review/edit thresholds visually — something the current hand-coded Python table doesn't offer today.

## Migration cost

**To Drools: HIGH** — introducing a JVM runtime and a separate KIE Server process into a Python-only monolith, rewriting the PRD §9.2 threshold table as DRL/decision tables, building a REST bridge from FastAPI for every alert evaluation, replicating today's per-equipment tunability + audit-logging (currently DB-backed, not a Drools built-in), validating the Hebrew-narration hooks and the trend-forecaster's structured-finding interface (the ADR 0002 seam for a future ML scorer) still compose correctly across the process boundary. **To ZEN Engine: LOW-MEDIUM** — a `pip install`, not a new service; the existing rule table would be re-expressed as a JSON Decision Model/decision table instead of Python if/else; the trend-forecaster and audit-logging stay untouched (ZEN only replaces the threshold-evaluation step); rollback is trivial (delete the dependency, keep the Python fallback).

## Decision

**Stay custom.** Do not swap in ThingsBoard or any platform-shaped rule engine now — the auditability requirement (ADR 0002: LLM narrates, never decides; every Alert traces to a rule or trend fit) is already met at zero infrastructure cost, and ThingsBoard specifically reproduces the exact footprint and architecture (separate platform + queue) the prior Kafka+ThingsBoard+Kubernetes attempt was rejected for on this same single-VPS constraint. **ZEN Engine is worth keeping on the radar as a defer-with-trigger**: adopt only if **(a)** the national-manager persona needs a no-code/visual way to author or review threshold rules beyond what a DB-backed admin UI can reasonably offer, or **(b)** the ruleset grows complex enough (many interacting conditions, need for conflict resolution across rules) that hand-rolled Python if/else becomes the harder-to-audit option. Neither condition holds today for a demo-stage single-tenant deployment (per prior guidance: don't prioritize hardening/infra swaps for pre-production/demo environments without real risk at stake). **Not applicable** to introduce Drools or any JVM-based BRMS at any point under the current FastAPI-monolith architecture decision, absent a separate ADR reversing that choice.

## Sources

- https://thingsboard.io/docs/user-guide/install/docker/
- https://thingsboard.io/docs/user-guide/rule-engine-2-0/overview/
- https://discourse.nodered.org/t/node-red-minimun-configuration/31416/2
- https://github.com/gorules/zen
- https://gorules.io/open-source
- https://pypi.org/project/zen-engine/
- https://pypi.org/project/durable-rules/
- https://docs.drools.org/latest/drools-docs/drools/KIE/index.html
- docs/adr/0001-live-cloud-demo-on-single-vps.md
- docs/adr/0002-deterministic-prediction-engine.md

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[thingsboard-rejected-again-for-pulses-single-vps-constraint]]
