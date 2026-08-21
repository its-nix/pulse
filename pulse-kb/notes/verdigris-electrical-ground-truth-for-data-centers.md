---
type: finding
domain: research
tags: ["competitive-landscape", "pdm-specialist", "vendor-research", "verdigris", "explainability"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["https://www.verdigris.co/", "https://support.verdigris.co/en/collections/65765-what-is-verdigris", "https://www.verdigris.co/resources/case-studies", "https://www.verdigris.co/industries/commercial-real-estate", "https://www.verdigris.co/pricing", "https://docs.verdigris.co/llms.txt"]
---

# Verdigris Electrical Ground Truth for Data Centers

## What it is

Verdigris (verdigris.co) has repositioned from general commercial-building energy monitoring to **"Electrical Ground Truth for AI Data Centers"**. Core capability: continuous per-circuit electrical waveform monitoring at **8,000 samples/sec**, vs. the once-per-second industry standard, used to (1) detect equipment degradation weeks-to-months early via harmonic-signature/THD-shift and phase-imbalance trending, and (2) recover "stranded" electrical capacity by validating safe operation up to ~92% of nameplate rating (vs. a conservative 60-80% de-rate), claiming 15-25% capacity recovery per circuit. Documented case studies: 800+ UPS rectifiers monitored for a major US data-center operator (4% found degrading, $3M unrealized savings, 6:1 ROI, 5-month payback); a Fortune 50 telecom cooling-tower gearbox failure caught 3 months early. Its earlier C&I/commercial-real-estate business is now served only through a third-party partner, EnergyHUB 360 — Verdigris itself sells direct only to AI Factory/Colocation/Enterprise Data Center operators.

## Pricing & GTM

Three SKUs (verdigris.co/pricing): **Cloud** (OpEx, from **$25,000/MW/year**, includes 8kHz sampling + "ML fault detection"), **Forge** (CapEx/perpetual license), **Sentinel** (custom, audit-grade, dedicated solution architect). Pilots run 30-90 days at one facility, no commitment; billing transitions from per-gateway (<1MW) to per-MW (~2MW/50 gateways). SOC 2 Type II certified. Target market: AI Factory, Colocation, Enterprise Data Center operators only — megawatt-scale power consumers, US-heavy customer base.

## Differentiation vs Pulse

- **Auditable/deterministic vs. black-box ML**: Pulse's prediction core has no ML in the decision path, chosen so results are auditable to corporate clients (LLM narrates only, in Hebrew). Verdigris markets "ML fault detection" as a paid feature without disclosing the model, training basis, or how alerts derive from ML vs. threshold logic — a marketing claim, not an audited one.
- **Sensing approach**: Verdigris requires proprietary CT-clamp hardware wired per circuit/breaker — intrusive panel-level sub-metering, not true single-point NILM disaggregation. Pulse's Track 2 NILM (still ~6 months out) targets non-intrusive monitoring from fewer sensing points, materially cheaper to deploy if realized.
- **Market/GTM**: Verdigris has withdrawn from general commercial-building/C&I direct sales in favor of hyperscale data centers; Pulse's beachhead is the opposite — a demo-first, single-tenant smart-building deployment covering HVAC, electrical, UPS, and environment holistically.
- **Pricing/deployment scale**: From $25,000/MW/year is a different cost class from Pulse's single 8GB VPS, tailnet-only, docker-compose deployment.
- **Hebrew-first UX**: No non-English localization evidence anywhere on Verdigris's site.

## Sources

- https://www.verdigris.co/
- https://support.verdigris.co/en/collections/65765-what-is-verdigris
- https://www.verdigris.co/resources/case-studies
- https://www.verdigris.co/industries/commercial-real-estate
- https://www.verdigris.co/pricing
- https://docs.verdigris.co/llms.txt

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[augury-machine-health]] [[nilmtk-nilmtk-contrib-for-track-2-nilm]]
