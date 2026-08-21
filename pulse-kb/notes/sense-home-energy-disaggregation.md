---
type: finding
domain: research
tags: ["competitive-landscape", "nilm-vendor", "vendor-research", "sense", "nilm-track2", "explainability"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["https://sense.com/", "https://sense.com/homes/product/", "https://sense.com/homes/technology/", "https://sense.com/utilities/", "https://sense.com/about/", "https://sense.com/homes/buy-monitor/"]
---

# Sense Home Energy Disaggregation

## What it is

A two-sided energy-intelligence platform, **not** a predictive-maintenance product. (1) Consumer/home monitor: CT sensors sample "electrical currents over 1 million times each second," feeding an ML model that performs NILM to auto-identify appliances by electrical signature, shows a live "what's on now" timeline, and benchmarks usage against neighbors. (2) Utility/grid-edge "Smart Meter Software": the same waveform-analysis engine embedded in next-gen (AMI 2.0) smart meters (e.g. via Landis+Gyr), giving utilities fault ID, load balancing, demand forecasting — deployed with PG&E, Georgia Power, Alliant Energy, Alabama Power, SCE, TIPMONT (18% peak-demand reduction case study cited). There is no fault-diagnosis-for-equipment-health or explainable rule-engine layer — Sense's core deliverable is energy disaggregation/visibility, not equipment failure prediction.

## Pricing & GTM

Two tracks: free-via-participating-utility-smart-meter (no subscription fee, eligibility-gated), or licensed B2B "software-as-a-service embedded model" into utility-deployed meters (no public per-meter price). US-only. No commercial-building or industrial PdM market segment mentioned anywhere in Sense's public materials.

## Differentiation vs Pulse

- **Domain**: Sense answers "what is consuming power in this home/meter"; Pulse answers "is this HVAC/panel/UPS/environment equipment about to fail" — different problem, only the sensing/signal-processing space overlaps with Pulse's future Track 2 NILM work.
- **Explainability**: Sense's device identification is an opaque ML classifier with no publicly documented decision logic; Pulse's predictions are deterministic and auditable, an LLM narrates only — a hard constraint Sense's architecture doesn't need to share, since its output (device labels/usage graphs) doesn't carry the same audit/liability weight as a maintenance alert.
- **Market/GTM**: US-only, dual-sided (DIY consumer + white-label utility B2B2C), now primarily distributed free via utility partnership rather than direct purchase; Pulse is single-tenant, demo-first B2B for one corporate client, self-hosted on one VPS.
- **Language/UX**: No non-English localization evidence; Pulse is Hebrew-first.
- **Infra scale**: Sense runs cloud-scale ML inference across ~100k+ homes and utility AMI fleets (AWS-hosted); Pulse deliberately runs a lightweight, non-ML, single-VPS deterministic stack — not comparable in infrastructure ambition, and Pulse's constraint is a deliberate scope choice.

## Sources

- https://sense.com/
- https://sense.com/homes/product/
- https://sense.com/homes/technology/
- https://sense.com/utilities/
- https://sense.com/about/
- https://sense.com/homes/buy-monitor/

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[bidgely-utilityai-nilm]] [[nilmtk-nilmtk-contrib-for-track-2-nilm]]
