# Pilot cost floor — 2 branches, 3 months (out-of-pocket, excl. founder labour)

Date: 2026-09-28. All prices checked 2026-09-28 unless noted.
Context: `docs/VISION.md` Phase 1 pilot shape (2 branches, 3 months, fixed fee
"that covers at least hardware and hosting"; separate pilot instance, not the demo VPS),
and the hardware shapes in
`docs/superpowers/specs/2026-09-28-ingestion-interface-design.md` §8 —
(a) vendor gateway pushing HTTP, (b) MQTT-only device, (c) Modbus meter polled by an edge script.

**Bottom line (Phase 1, both branches, 3 months, ex-VAT-ish, before contingency):**

| Hardware shape | Phase 1 floor (2 branches + 3 mo SIM + 3 mo hosting) |
|---|---|
| **B — Shelly Pro 3EM (120 A CTs) + Teltonika RUT200** | **≈ ₪2,000** (EU prices) / ≈ ₪2,560 (Shelly bought from Israeli importer) |
| B' — Shelly Pro 3EM-400 (400 A CTs) + RUT200 | ≈ ₪2,820 |
| **A — Eastron SDM630MCT + 3×250 A split-core CTs + Teltonika TRB246 (RS485, shape c)** | **≈ ₪3,290** |
| Phase 2 add-on (1 wired vibration sensor per branch, ×2) | **≈ ₪2,000** on shape A; ≈ ₪2,360 on shape B (needs RS485 gateway swap) |

Recommended quote floor: add **~20% contingency** (shipping, import handling, cables,
DIN PSU, one spare device) → **≈ ₪2,400 (B) to ≈ ₪4,000 (A)** for Phase 1.

FX: Bank of Israel representative rates 2026-09-28 — **USD 1 = ₪3.066, EUR 1 = ₪3.4877**
(BoI SDMX API `edge.boi.gov.il`, cross-checked with ECB EUR/ILS 3.4854 same day).

---

## 1. Summary table

"Unit price" is exactly as listed by the vendor; VAT status as the page states it
(EU-store "incl. VAT" means the seller's EU VAT, which you would not pay on export to
Israel — Israeli import VAT applies instead, see §3). Treat all as ± 15%.

### Per branch — Shape A: Modbus meter + CTs + cellular RS485 gateway (spec §8c)

| Item | Unit price | ₪ | Source (checked 2026-09-28) |
|---|---|---|---|
| Eastron SDM630MCT (MID, Modbus RTU) + 3× ESCT-T24 250 A/1 A split-core CTs, bundle | €289.34 (as listed; VAT status not shown) | 1,009 | https://qualiwatt.pro/en/products/deye-three-phase-meter-250a-eastron-sdm-630-mct-split-core-ct-esct-t24-3-pcs-250a-1a |
| (cross-check) SDM630MCT-MODBUS-MID V2 meter alone | €129.00 excl. VAT | 450 | https://chargingshop.eu/product/eastron-sdm630mct-modbus-mid-v2/ |
| (cross-check) 3× SCT024TS 150 A/5 A split-core CTs | SEK 179 each incl. VAT (SEK 537 / set) | — | https://www.energibutiken.se/en/three-phase-electricity-meters/399-split-core-current-transformers-3-x-100a-esct-t24-100a-5a.html |
| Teltonika TRB246 (LTE Cat 4, RS232/RS485, Modbus RTU master, MQTT/HTTP data-to-server, RutOS) | €135.00 excl. VAT | 471 | https://www.getic.com/product/teltonika-trb246-industrial-iot-gateway |
| Mean Well HDR-15-24 DIN-rail 24 V PSU (gateway/sensor power; may be unnecessary if the gateway's own adapter is used) | $12.20 | 37 | https://www.digikey.com/en/products/detail/mean-well-usa-inc/HDR-15-24/7703794 |
| **Per branch, shape A** | | **≈ 1,517** | |

### Per branch — Shape B: all-in-one meter pushing HTTP/MQTT (spec §8a/b) + cellular router

| Item | Unit price | ₪ | Source |
|---|---|---|---|
| Shelly Pro 3EM (3× 120 A CTs incl., LAN/Wi-Fi, gen2 firmware: MQTT, HTTP/webhooks, scripts) — Shelly EU store | €157.90 incl. VAT | 551 | https://www.shelly.com/products/shelly-pro-3em-x1 (price via store's product JSON) |
| — same, Israeli official importer (Ozzi) | ₪825 incl. 18% VAT | 825 | https://ozzi.co.il/product/שלי-פרו-shelly-pro-3em-מונה-חשמל-חכם-תלת-פאזי-לבית-ר/ |
| — Shelly Pro 3EM-400 (3× 400 A CTs) if the main feeder exceeds 120 A | €273.90 incl. VAT | 955 | https://www.shelly.com/products/shelly-pro-3em-400 |
| Teltonika RUT200 (LTE Cat 4 router, 2× Ethernet; no serial port) | €92.62 excl. VAT | 323 | https://www.getic.com/product/teltonika-rut200-lte-cat4-router |
| (alt.) Teltonika RUT241 (LTE Cat 4, Lua scripting, Modbus TCP, MQTT) | €138.75 excl. VAT | 484 | https://www.getic.com/product/teltonika-rut241-lte-router |
| **Per branch, shape B (EU Shelly 120 A + RUT200)** | | **≈ 874** | |
| Per branch, shape B (Israeli Shelly + RUT200) | | ≈ 1,148 | |
| Per branch, shape B' (Pro 3EM-400 + RUT200) | | ≈ 1,278 | |

### Shape (a) with a vendor's own commercial gateway
**Price not found.** Commercial clamp-on CT systems with their own gateway/cloud
(the case where A-Unite already has a preferred product) are quote-only. If A-Unite
supplies and prices that hardware, it drops out of our floor entirely.

### Recurring — both branches, 3 months

| Item | Price | ₪ (3 months) | Source |
|---|---|---|---|
| 019 Mobile "SIM Data" IoT plan: 2 GB/month, ₪12/month, SIM ₪10 one-off (fixed IP +₪15/month optional) | ₪12/mo + ₪10 | 46 per branch → **92** | https://www.kamazeole.co.il/packages/cell/company/1/019 (comparison site listing 019's plan; 019's own page not fetched) |
| (alt.) Partner-network prepaid data SIM, 12 GB valid 36 months | ₪149 one-off | 298 for 2 | https://www.shipshop.co.il/p/כרטיס_סים_דאטה_ברשת_פרטנר_לגלישה_באינטרנט_SIM_DATA_12GB_-_תקף_ל36_חודשים |
| Hetzner Cloud CX43 (8 GB RAM, shared vCPU, DE/FI), new price from 15 Jun 2026 | €15.99/mo excl. VAT, excl. IPv4 | **167** | https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/ |
| (alt.) Hetzner CX33 (4 GB) | €8.49/mo | 89 | same |
| (alt.) Hostinger KVM 2 (8 GB) | $8.99/mo promo, renews $14.99/mo; promo requires paying a multi-month term upfront | ≈ 83–138 | https://www.hostinger.com/vps-hosting |
| Hetzner primary IPv4 | **Not verified** (a small monthly add-on, order of €1) | ~10 | — |
| Hetzner backups (optional, +20% of server price) | — | ~33 | — |

Data volume check: 1-minute readings of ~10 fields per branch are well under 100 MB/month,
so 2 GB/month covers telemetry plus router firmware/RMS overhead.

### Phase 2 add-on — one vibration sensor on an HVAC compressor, per branch

| Item | Unit price | ₪ | Source |
|---|---|---|---|
| Banner QM30VT2 (2-axis RMS velocity + temperature, Modbus RTU over RS-485, M12 pigtail) | $325.00 | 996 | https://www.walkerindustrial.com/Banner-Engineering-Wireless-p/qm30vt2.htm (also $314–$325 at other US distributors) |
| Shape A: sensor daisy-chains on the TRB246's RS-485 bus | — | 0 extra | — |
| Shape B: swap RUT200 → TRB246 (RUT200 has no serial port) + 24 V PSU | +€42.38 + $12.20 | +185 | Getic pages above |
| **Phase 2, both branches** | | **≈ 1,993 (A) / ≈ 2,363 (B)** | |
| (alt.) NCD Type 84 wireless 3-axis vibration/temp sensor + Enterprise IIoT Gateway Lite | $366.95 + $379.00 | 2,287 per branch | https://store.ncd.io/product/smart-industrial-iot-wireless-vibration-temperature-sensor-2/ |

Cable run from the compressor (rooftop/plant room) to the panel/gateway is not priced;
if long, a wireless sensor (NCD class, or LoRaWAN) becomes the cheaper *install*
even though the hardware is dearer.

### Totals (₪, before contingency)

| | Shape A | Shape B (EU) | Shape B (IL importer) | Shape B' (400 A) |
|---|---|---|---|---|
| Hardware, 2 branches | 3,035 | 1,747 | 2,296 | 2,557 |
| SIM, 2 × 3 months | 92 | 92 | 92 | 92 |
| Hosting CX43, 3 months | 167 | 167 | 167 | 167 |
| **Phase 1 floor** | **≈ 3,294** | **≈ 2,007** | **≈ 2,555** | **≈ 2,816** |
| Phase 2 add-on (×2) | ≈ 1,993 | ≈ 2,363 | ≈ 2,363 | ≈ 2,363 |

---

## 2. Assumptions

- **Three CTs per branch** on the main 3-phase incomer (per-phase current needed for
  phase-balance rules). Main-feeder rating unknown — a branch on a >120 A supply needs
  the 250 A (shape A) or 400 A (shape B') CTs. **Ask A-Unite for the incomer rating.**
- The branch network is off-limits; each branch gets its own cellular router + SIM.
- Hardware is **bought, not leased**, and written off inside the pilot (it can be reused
  for roll-out branches, so the real cost is lower if the pilot converts).
- Hosting: one separate pilot VPS (VISION Phase 2), 8 GB. Hetzner is in Germany/Finland;
  if the bank's security review demands Israeli data residency, a local cloud region
  (e.g. AWS/GCP/Azure Israel) will cost several times more — **not priced**.
- Prices are single-unit list prices from EU/US distributors; no volume discount.
- FX at BoI representative rates of 2026-09-28 (above).

## 3. VAT, import and what's not priced

- **Israeli VAT is 18%** (raised from 17% on 1 Jan 2025; the 2026 budget kept it at 18% —
  https://www.vatupdate.com/2025/12/10/israel-approves-2026-budget-vat-stays-at-18-expands-exemptions-eases-bank-entry-rules/ ,
  https://www.auxadi.com/blog/2025/02/05/israel-vat-increases/). Israeli import VAT
  (18%) is charged at customs on imported hardware; for a VAT-registered business
  (עוסק מורשה) it is reclaimable, so the floor above is effectively ex-VAT. Invoices to
  A-Unite carry 18% VAT on top.
- **Not priced:** international shipping (est. €20–60 per order), customs brokerage/handling,
  possible MoC (Ministry of Communications) type-approval requirement for imported cellular
  routers — buying Teltonika through an Israeli distributor avoids the question but was
  **not price-checked**; Hetzner IPv4 (small); antennas beyond those in the box; cabling.
- **Installation labour: excluded — A-Unite's.** Work inside a main electrical panel in
  Israel requires a licensed electrician (חשמלאי מוסמך). No credible public per-job
  figure found, so not priced.

## 4. Explicitly excluded

- Founder labour (separate input, §5).
- A-Unite's margin, project management, and installation/decommissioning labour.
- Bank-side costs (security review, IT time).
- Insurance, legal review of the subcontract, and any bank-supplier onboarding costs.

## 5. How to turn this into a price

```
PilotPrice (to A-Unite, ex-VAT) =
      Floor_phase1 × (1 + C)                  # out-of-pocket, C = contingency ≈ 0.20
    + [Floor_phase2 × (1 + C)]                # only if phase 2 is in scope
    + RATE × H                                # founder labour
    + M                                       # optional Nix margin / risk premium

Invoice = PilotPrice × 1.18                   # Israeli VAT
A-Unite's price to the bank = PilotPrice + A-Unite hardware install + A-Unite margin
```

`RATE` is left as a variable (₪/hour).

**Suggested hours `H` for one person, 3-month pilot — ESTIMATE, not measured:**

| Work | Hours (estimate) |
|---|---|
| Pilot instance setup: separate VPS, TOTP accounts, audit log, backups, TLS, per-gateway tokens (VISION Phase 2 / spec §4.4) | 20 |
| Ingestion adapter for the chosen hardware (TRB246 data-to-server config or Shelly script/MQTT bridge, spec §8) + bench test with one real device | 20 |
| Commissioning support with A-Unite (2 site visits or remote sessions, device config, SIM activation, first-data checks) | 12 |
| Monitoring: data-continuity checks, gateway-offline follow-up, ~2 h/week × 13 weeks | 26 |
| Baseline/threshold tuning on real branch data | 16 |
| Reviews: finding triage with facilities staff, audit export in a maintenance review, ~6 × 3 h | 18 |
| Close-out report against the three success criteria | 10 |
| Subtotal | 122 |
| Contingency ~15% | 18 |
| **H (estimate)** | **≈ 140 hours** (range 110–170) |

Phase 2 adds roughly 10–15 hours (second Modbus register map, vibration rules/thresholds).

Worked example (for shape only): shape A, phase 1 only, C = 0.20 →
`3,294 × 1.2 + RATE × 140 ≈ ₪3,950 + 140·RATE` (ex-VAT, before margin `M`).
