---
type: decision
domain: engineering
tags: ["executive-summary", "synthesis", "competitive-landscape", "tech-stack", "next-steps"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["docs/superpowers/specs/2026-08-21-competitor-and-stack-research-design.md"]
---

# Competitor and Tech-Stack Research — Executive Summary and Next Steps

Top-level wrap-up of the 2026-08-21 research run (plan: `docs/superpowers/specs/2026-08-21-competitor-and-stack-research-design.md`; 17 component notes). Read this first; drill into the linked notes for evidence and sourcing.

## Competitive landscape — where Pulse sits

Two very different competitor tiers, neither of which occupies Pulse's actual position:

- **BMS incumbents** ([[honeywell-forge-performance-for-buildings-pdm]], [[siemens-building-x]], [[johnson-controls-openblue]], [[schneider-electric-ecostruxure]]) are enterprise SaaS platforms sold at quote-based, portfolio-scale pricing (Honeywell's point-band SKUs; JCI's $400K→$1.1M/yr Forrester-modeled ramp) to large multi-site real-estate portfolios, hosted multi-tenant in vendor clouds with no disclosed self-host/tailnet option. Their newest "AI" layers are explicitly or ambiguously black-box — Honeywell's own PdM user guide confirms a Transformer Encoder neural net drives its Health Score/Next-Service-Due predictions; Siemens, JCI, and Schneider all use undisclosed "AI-driven"/"agentic AI" language without publishing model type or decision logic (Siemens's rule-based FDD/Rules apps are the one honest exception — see caveat below). None show Hebrew localization or a single-VPS/single-tenant deployment mode.
- **PdM/NILM specialists** ([[augury-machine-health]], [[verdigris-electrical-ground-truth-for-data-centers]], [[sense-home-energy-disaggregation]], [[bidgely-utilityai-nilm]]) each solve one narrow slice (rotating-machinery vibration, data-center electrical ground-truth, home energy disaggregation, utility-scale load disaggregation) with proprietary ML or analyst-reviewed pipelines, sold at industrial or utility scale — none cover Pulse's unified HVAC+electrical+UPS+environment scope for a single corporate client.

**Pulse's differentiation is structural, not incremental**: (1) a deterministic rule engine + rolling-regression forecaster where every prediction traces to a readable rule, LLM narrating only in Hebrew — auditable in a way no incumbent's newest AI layer currently matches; (2) single-tenant, single-8GB-VPS, tailnet-only deployment purpose-built for one bank-branch-network pilot, the inverse of every incumbent's multi-site enterprise-quote GTM; (3) Hebrew-first UX and narration, unaddressed by any reviewed competitor; (4) unified scope that no point-solution specialist matches.

**Honest caveat**: Siemens Building X's FDD/Rules apps are genuinely rule-based too, so "deterministic vs. black-box" isn't a clean wedge there specifically — the sharper Siemens-facing differentiator is Pulse's trend forecasting plus its stricter LLM-narration-only discipline, not rules-vs-ML per se.

## Tech-stack — what to build vs. adopt

Full component-by-component table and rationale: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]]. Headline pattern: every "defer"/"not applicable" verdict rests on one test — *does this tool need a second service/runtime/queue, reproducing the Kafka+ThingsBoard+Kubernetes shape ADR 0001 already rejected?* Only Grafana clears the bar for immediate adoption; TimescaleDB and the custom rule engine are already the right call; everything else is a deliberate, triggered deferral, not a gap.

## Recommended next steps

1. **Adopt Grafana now** — single container, reads the existing TimescaleDB directly, near-zero cost, no infra-shape risk. The lowest-effort, highest-payoff action from this whole research run.
2. **Do nothing to the rule engine or TimescaleDB** — both already beat their off-the-shelf alternatives on merits, not just cost ([[alerting-rules-engine-off-the-shelf-vs-custom]], [[timescaledb-vs-influxdb-for-pulse]]). Resist re-litigating these without a new trigger.
3. **Watch, don't build, the deferred items** — re-evaluate ThingsBoard/OpenRemote only if Pulse pivots to a multi-site/multi-tenant SaaS product with dedicated multi-node infra budget ([[thingsboard-rejected-again-for-pulses-single-vps-constraint]], [[openremote-as-a-fastapi-backend-replacement]]); stand up Mosquitto only when Track 2 NILM hardware needs MQTT ([[mqtt-broker-choice-mosquitto-vs-emqx]]); adopt NILMTK core + nilmtk-contrib's classical extra only at Track 2 kickoff ([[nilmtk-nilmtk-contrib-for-track-2-nilm]]).
4. **Feed the competitive-differentiation narrative above into client-facing messaging** — directly relevant to the Todoist task ["Create the website that advertises our technology"](https://app.todoist.com/app/task/create-the-website-that-advertises-our-technology-6hGqvFmc6fh7c7Mx) (id `6hGqvFmc6fh7c7Mx`), which already scopes messaging to what the live demo actually does (v0.1/v0.2 shipped; NILM/Track 2 not yet a claim to make) — this note's differentiation points (auditability, single-VPS/tailnet deployment, Hebrew-first, unified scope) are safe, evidenced claims to use there now.
5. **Review and promote**: all 17 component notes plus this one are `status: draft`. Read `pulse-tech-stack-recommendations-vs-open-source-alternatives` and this note first; promote to `evergreen` once checked against reality, or correct/supersede what's wrong.
6. **Land the branch** — this research (spec + 18 notes + the `kb/`→`pulse-kb/` rename) is committed on `kb-bootstrap` but not yet pushed or opened as a PR.

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[honeywell-forge-performance-for-buildings-pdm]] [[siemens-building-x]] [[johnson-controls-openblue]] [[schneider-electric-ecostruxure]] [[augury-machine-health]] [[verdigris-electrical-ground-truth-for-data-centers]] [[sense-home-energy-disaggregation]] [[bidgely-utilityai-nilm]]
