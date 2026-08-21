---
type: finding
domain: research
tags: ["competitive-landscape", "nilm-vendor", "vendor-research", "bidgely", "explainability"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["https://www.bidgely.com/technology/disaggregation/", "https://www.bidgely.com/", "https://www.bidgely.com/democratizing-disaggregation-how-bidgelys-daas-will-empower-all-energy-ecosystem-partners/", "https://www.bidgely.com/technology/disaggregation-as-a-service/", "https://www.bidgely.com/solutions/customer-engagement/"]
---

# Bidgely UtilityAI NILM

## What it is

Bidgely (founded 2011, Mountain View; formerly MyEnerSave) sells **"UtilityAI"** — a cloud NILM platform sold to electric/gas utilities, not buildings or end customers directly. It ingests standard smart-meter interval data (AMI, 15-min) plus high-frequency AMI 2.0 signals with **zero additional sensors/hardware**, disaggregating consumption into ~12 appliance-level categories (HVAC incl. fuel-type detection, EV charging, water heating, pool pumps, solar PV) at 15-min resolution, trained on "ground truth data from tens of thousands of homes," protected by 16+ patents. Product surface: customer-engagement portals, DSM program optimization, EV/electrification targeting, energy-theft detection, gas disaggregation, grid/DER planning, short-term load forecasting, and "Disaggregation as a Service" (DaaS) exposing the engine via API. Deployable "in your cloud or ours" (AWS, Snowflake, Databricks, Azure, Oracle).

## Pricing & GTM

Not publicly disclosed — all commercial terms gated behind "Contact Us," consistent with enterprise, utility-scale, multi-year B2B2C contracts. Target market: electric/gas utilities (B2B2C) globally — named accounts include Ameren, APS, PSEG, SDG&E, Hydro One (Canada), Sorgenia (Italy); contracts cover 15M+ homes. No commercial-building/facility-operator market segment mentioned anywhere.

## Differentiation vs Pulse

Different problem and different buyer, not a head-to-head competitor for Pulse's current PRD.

- **Prediction philosophy**: Bidgely's core IP is ML-based load disaggregation — a black-box, probabilistic technique by design. Pulse's rule engine + rolling-regression forecaster is deterministic and explicitly auditable, with Hebrew LLM narration kept strictly out of the decision path.
- **Buyer/market**: Bidgely sells multi-year contracts to utilities for their residential/SMB ratepayer base; Pulse sells directly to a corporate client (bank branch network) for equipment-level PdM inside their own buildings. Bidgely has no fault-prediction or maintenance-scheduling use case at all.
- **Data source**: Bidgely disaggregates from a single whole-building smart meter with zero added sensors — Pulse's v0.1 product is built on direct equipment/environment sensor telemetry, not meter disaggregation (Track 2 NILM would compete more directly on this specific sub-capability).
- **Relevance**: Primarily a forward-looking reference for Track 2 NILM (disaggregation techniques, patent landscape, "zero extra hardware" positioning), not a competitor on the current PdM/facilities product.

## Sources

- https://www.bidgely.com/technology/disaggregation/
- https://www.bidgely.com/
- https://www.bidgely.com/democratizing-disaggregation-how-bidgelys-daas-will-empower-all-energy-ecosystem-partners/
- https://www.bidgely.com/technology/disaggregation-as-a-service/
- https://www.bidgely.com/solutions/customer-engagement/

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[sense-home-energy-disaggregation]] [[nilmtk-nilmtk-contrib-for-track-2-nilm]]
