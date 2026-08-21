---
type: finding
domain: research
tags: ["competitive-landscape", "bms-incumbent", "pdm", "vendor-research", "honeywell", "black-box-ai", "explainability"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["https://buildings.honeywell.com/us/en/products/by-category/building-management/software/cloud-software/predictive-maintenance", "https://buildings.honeywell.com/us/en/products/by-category/building-management/software/cloud-software/forge-value", "https://www.honeywell.com/us/en/honeywell-forge", "https://prod-edam.honeywell.com/content/dam/honeywell-edam/hbt/en-us/documents/manuals-and-guides/user-manuals/hon-ba-hbs-honeywell-forge-for-buildings-pdm-user-guide-31-00866-3.pdf"]
---

# Honeywell Forge Performance+ for Buildings PdM

## What it is

Honeywell Forge is a broad enterprise IoT/AI platform; the relevant product is **Forge Performance+ for Buildings | Predictive Maintenance (PdM)**, sitting on top of **Forge Value+** (a BMS-agnostic cloud analytics layer). PdM connects to a site's existing BMS via a common integration layer (no rip-and-replace) and requires "RBM Base Connectivity" ([product page](https://buildings.honeywell.com/us/en/products/by-category/building-management/software/cloud-software/predictive-maintenance)).

It ships **two distinct detection layers**:

1. A deterministic **Fault/Rule engine** — a library of configurable analytical rules per asset (e.g. "Chiller running without demand", "Outside Air Temperature sensor value out of limit"), manageable per-asset via a Rule Summary dashboard (enable/disable/edit).
2. A newer **"AI-Predictive Asset Maintenance"** module (AHU/FCU/Chiller only, onboarded per-site by Honeywell), which computes a daily Health Score (Mechanical/Controls/Overall), an Asset Criticality score, a predicted Next Service Due date, and SME-authored Recommendations mapped to ~18 named fault modes.

Crucially, the official **PdM User Guide (Rev. 3, Dec 2025)** discloses the AI-Predictive module's architecture explicitly: *"We use a sophisticated Transformer Encoder neural network… enhanced with Domain-Guided Attention and Anchor Creation"* — a genuine black-box model, not just marketing language, trained/onboarded per-site against ~15 fault-mode training features ([PdM User Guide PDF](https://prod-edam.honeywell.com/content/dam/honeywell-edam/hbt/en-us/documents/manuals-and-guides/user-manuals/hon-ba-hbs-honeywell-forge-for-buildings-pdm-user-guide-31-00866-3.pdf)). This transformer module coexists with, but does not replace, the older deterministic rule engine.

## Pricing & GTM

Quote-based only, no public price list. Forge Value+ is priced by the number of BMS points sent to the cloud; PdM itself uses SKU'd "point-band" packages (e.g. `BMS-PDM-BASE-500`, `BMS-PDM-ADD-100`) — pricing scales with connected-point volume per site, not a flat per-building fee ([PdM product page](https://buildings.honeywell.com/us/en/products/by-category/building-management/software/cloud-software/predictive-maintenance)). Target market is large multi-site portfolios: the Portfolio Summary widget is explicitly gated to users with 2+ sites, and the AI-Predictive module's per-site onboarding is currently limited to US/EU/UAE data centers.

## Differentiation vs Pulse

- **Auditability**: Honeywell's flagship AI layer is a confirmed transformer neural net — not directly traceable to a single readable rule for its Health Score / Next-Service-Due outputs. Pulse's rule engine + rolling-regression forecaster is deterministic and fully explainable end-to-end for every prediction, which Forge cannot claim for its newer AI layer (the legacy rule engine alone could claim it, but that is not the product's headline capability).
- **Scale/GTM**: Point-band SaaS pricing and 2+-site portfolio gating make Forge PdM a poor and likely cost-prohibitive fit for a single-VPS, single-bank-branch-network demo — Pulse's GTM directly targets the segment Forge is not optimized for.
- **Localization**: No evidence of Hebrew support anywhere in Forge's materials (English/EU/UAE-only onboarding regions).
- **Deployment model**: Forge is Honeywell-hosted multi-tenant cloud SaaS with no disclosed self-host/tailnet option; Pulse runs entirely within the client's own tailnet on one VPS with no public ports.

## Sources

- https://buildings.honeywell.com/us/en/products/by-category/building-management/software/cloud-software/predictive-maintenance
- https://buildings.honeywell.com/us/en/products/by-category/building-management/software/cloud-software/forge-value
- https://www.honeywell.com/us/en/honeywell-forge
- https://prod-edam.honeywell.com/content/dam/honeywell-edam/hbt/en-us/documents/manuals-and-guides/user-manuals/hon-ba-hbs-honeywell-forge-for-buildings-pdm-user-guide-31-00866-3.pdf

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[siemens-building-x]] [[johnson-controls-openblue]] [[schneider-electric-ecostruxure]]
