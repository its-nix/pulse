# Competitor landscape & tech-stack research — plan

**Date:** 2026-08-21
**Status:** Approved design, pre-execution
**Related:** ADR 0001 (single-VPS live demo), ADR 0002 (deterministic prediction engine),
`docs/superpowers/specs/2026-07-09-pdm-v0.1-design.md` (current stack), `CONTEXT.md`
(glossary), `kb/CLAUDE.md` (note conventions)

This document is the **plan** for a research effort; it does not contain the findings
themselves. Findings land as atomic notes in `kb/notes/` (see §5).

## 1. Purpose

Combined market + tech-stack research, in that order and dependency:

1. **Market landscape** — who are we actually competing against for the corporate-client
   deal, and what do their products/pricing/positioning look like?
2. **Tech-stack evaluation** — should any part of our current lean, single-VPS stack
   (FastAPI monolith + React/TS/Vite PWA + PostgreSQL/TimescaleDB + Caddy, no message
   broker — per `2026-07-09-pdm-v0.1-design.md`) be swapped for an open-source tool,
   informed by what (1) reveals about how incumbents built theirs?

Output is a single combined effort producing both an engineering decision-support
result and a client-pitch positioning summary — not two separate research passes.

## 2. Why this matters now

The previous (pre-rewrite) implementation targeted Kafka + Kafka Connect + Schema
Registry + ThingsBoard + TimescaleDB on GKE and was **never fully wired end-to-end**
(ADR 0001). That stack was rejected for a single-VPS budget. Any recommendation that
touches ThingsBoard, a message broker, or a Kubernetes-shaped tool must explicitly
address why this attempt would succeed where the last one didn't — otherwise it's not
a real recommendation, it's the same mistake with a new coat of paint.

## 3. Scope — four tiers, ~20 research targets

### Tier 1 — Incumbent BMS/PdM vendors (market landscape)
Honeywell Forge, Siemens Building X, Johnson Controls OpenBlue, Schneider Electric
EcoStruxure, and one PdM specialist (Augury or Senseye — pick whichever has more
public technical/pricing detail available).

**Dimensions:** capabilities, pricing model, target market/geography, underlying tech
architecture where publicly discoverable, and explicit differentiation vs. Pulse
(deterministic/auditable predictions, Hebrew-first UX, single-tenant demo-first GTM).

### Tier 2 — Open-source IoT/BMS platforms (build-vs-adopt)
ThingsBoard (highest priority — this is literally what the prior implementation tried
and dropped, so this research either vindicates that decision or finds what changed),
OpenRemote, Home Assistant/Node-RED (lightweight end).

**Dimensions:** constrained-best-fit (does it fit a single 8GB VPS alongside our
existing services?) vs. unconstrained-best-fit (best-in-class regardless of
footprint), plus migration cost from our current custom backend to adopt it.

### Tier 3 — Data-layer components (targeted swaps, not full-platform adoption)
Evaluated against what the current stack **already has**, not from a blank slate:

| Component | Current state | Comparison |
|---|---|---|
| Time-series storage | **Already TimescaleDB** (decided, ADR-adjacent) | Sanity-check only: is TimescaleDB still the right call vs. InfluxDB, or is this settled and out of scope? |
| Dashboarding | Custom React frontend; no ops-facing dashboard tool | Grafana (for internal/ops monitoring, not the client-facing product UI) vs. staying custom |
| MQTT/ingestion broker | **None today** — direct DB writes, in-process dispatch (explicitly chosen over a broker) | EMQX vs. Mosquitto, evaluated for *when* it becomes needed (real NILM hardware sensors, Track 2) — not whether to add one now |
| Alerting/rules engine | **Custom rule engine already built** (ADR 0002 — deterministic, auditable, LLM narrates only) | Document why off-the-shelf rules engines (e.g. ThingsBoard's) don't fit the auditability requirement, rather than proposing a swap |

### Tier 4 — NILM (Track 2, ~6 months out)
Scoped to commercial/tooling, explicitly **not** overlapping the teammate-owned
Todoist task *"Create a literature survey of what is done in the PDM and NILM
field"* (assigned uid `41949888`) which covers datasets (CWRU, IMS, FEMTO/PRONOSTIA,
REDD/UK-DALE/PLAID) and disaggregation algorithms (NILMTK, seq2point/seq2seq,
GAN-based) — that stays a separate research thread.

- **Vendors (3):** Sense, Verdigris, Bidgely — commercial energy-disaggregation
  products, evaluated as market competitors for the eventual Track 2 capability.
- **OSS tooling (1):** NILMTK / NILMTK-contrib — evaluated as build-vs-buy for the
  disaggregation pipeline itself (complements, doesn't duplicate, the algorithms
  survey).

## 4. Methodology

- **Primary sources only** — vendor docs, pricing pages, official GitHub repos,
  release notes, case studies. Not secondary blog write-ups or aggregator listicles.
- Every claim in every note cites its source (required by kb schema for
  `domain: research` notes).
- Tool comparisons (tiers 2, 3, 4-tooling) each produce three things: the constrained
  pick, the unconstrained pick, and a migration-cost estimate — a large estimate is
  itself a reason to not adopt the unconstrained pick, per team direction.
- Vendor comparisons (tiers 1, 4-vendors) each produce: capabilities, pricing,
  target market, architecture (if known), and differentiation vs. Pulse.

## 5. Execution

A dynamic `Workflow` script (explicit multi-agent orchestration, opted into by the
team for this task), phased so market research feeds tech-stack research:

- **Phase 1 — Market.** Parallel `agent()` calls, one per tier-1/tier-4-vendor
  cluster, each using WebSearch/WebFetch against primary sources, returning
  schema-validated structured findings (capabilities/pricing/architecture/citations).
- **Phase 2 — Tech stack.** Parallel `agent()` calls, one per tier-2/tier-3/
  tier-4-tooling target, run after Phase 1 so agents can reference any stack
  choices Phase 1 surfaced about incumbents. Same structured-findings discipline,
  informed by the "current state" column in §3's table (not blank-slate).
- **Phase 3 — Synthesis.** One agent merges everything into constrained/unconstrained/
  migration-cost tables per tool, a vendor-differentiation table, and a short
  competitive-positioning summary usable for client narrative. Explicitly flags
  anything ThingsBoard/broker/Kubernetes-shaped per §2.

The workflow returns structured data; it does **not** write kb notes directly.

## 6. Deliverable — atomic kb notes

Per `kb/CLAUDE.md`, output is **not** one report but one-concept-per-note atomic
notes, written afterward via the `kb-write` skill (dedup check already run — no
existing competitor/stack notes found in `kb/notes/` — decompose, write, self-check):

- One `finding` note per vendor (tiers 1, 4) — capabilities/pricing/differentiation.
- One `finding` or `decision` note per tool comparison (tiers 2, 3, 4-tooling) —
  constrained pick, unconstrained pick, migration cost, recommendation.
- One `decision` note synthesizing the overall stack recommendation, linking to
  every component note.
- One note cross-linking the NILM vendor/tooling findings to the teammate's
  literature-survey Todoist task, so it's discoverable from both sides.
- All tagged `domain: research`, relevant `tags:` (e.g. `pdm`, `nilm`, `tech-stack`,
  `competitor`), `sources:` populated, anchored with `[[wikilinks]]` from at least
  one related existing note (e.g. `deterministic-prediction-engine` for the
  rules-engine comparison).

## 7. Out of scope

- Re-deriving NILM datasets/algorithms (owned by the existing literature-survey task).
- Full RFP-style vendor pricing negotiation or procurement — public pricing signals
  only.
- Any actual migration/implementation — this is research, not a build task.
