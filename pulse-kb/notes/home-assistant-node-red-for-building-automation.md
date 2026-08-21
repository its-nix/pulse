---
type: finding
domain: engineering
tags: ["tech-stack", "build-vs-buy", "single-vps", "home-assistant", "node-red", "bacnet", "protocol-gap"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["https://www.home-assistant.io/installation/", "https://www.home-assistant.io/installation/linux", "https://nodered.org/docs/getting-started/raspberrypi", "https://www.home-assistant.io/integrations/modbus/", "https://community.home-assistant.io/t/bacnet-support/12290", "https://www.home-assistant.io/integrations/flexit_bacnet/", "https://www.home-assistant.io/developers/license/", "https://github.com/node-red/node-red/blob/main/LICENSE"]
---

# Home Assistant + Node-RED for Building Automation

## Current state

The lightweight end of the OSS IoT platform spectrum Pulse surveyed (contrasted with the heavier, already-rejected ThingsBoard+Kafka+K8s attempt). Neither tool is purpose-built for commercial BMS/PdM: Home Assistant (HA) is a home/light-commercial automation hub (entity model, Lovelace dashboards, its own SQLite/Postgres "recorder" history DB); Node-RED is a general-purpose visual flow-programming runtime.

## Constrained pick (fits the 8GB VPS)

**Neither full HAOS nor full HA+Node-RED** — if anything from this pairing is used at all, it's **Node-RED alone** as a thin optional integration/glue container, not the Home Assistant hub.

Official HAOS minimum is 2GB RAM + 2 vCPUs ([home-assistant.io/installation/](https://www.home-assistant.io/installation/)) — a meaningful bite out of an 8GB VPS already carrying Postgres/TimescaleDB, FastAPI, Caddy, and the React frontend. HA Container is lighter but has **no official RAM figure published** ([home-assistant.io/installation/linux](https://www.home-assistant.io/installation/linux)); community reports put base HA Container around 0.5-1GB, growing with integrations/history. Node-RED itself is genuinely tiny and tuned for constrained hardware — its own Raspberry Pi guide scales `--max-old-space-size` from 128MB (Pi Zero 2 W, 512MB RAM) to 1024MB (Pi 4, 4GB+) — cheap to add. But adopting the **full HA hub duplicates** functionality Pulse already owns: HA's entity/state model and recorder DB would become a second source of truth alongside Postgres/TimescaleDB, and its YAML/UI automation engine would sit next to Pulse's existing deterministic rule engine — fragmenting the single auditable decision path CLAUDE.md requires. Protocol fit is uneven too: Modbus (relevant to electrical panel/UPS) is an official core HA integration, but **BACnet (the dominant commercial-HVAC/BMS protocol) has no official core integration at all** — only device-specific exceptions (e.g. `flexit_bacnet`) and community/HACS add-ons ([community thread](https://community.home-assistant.io/t/bacnet-support/12290)), a support-risk for a paying corporate client's HVAC estate.

## Unconstrained pick (best-in-class regardless of footprint)

Home Assistant + Node-RED, same tool, fuller deployment (HAOS + Supervisor + HACS + Node-RED add-on) — footprint isn't the limiting factor for this pairing, **capability is**. More RAM doesn't buy anything qualitatively different: there's no "enterprise BMS edition" — a bigger box just gives headroom for HACS's community BACnet/Zigbee/Z-Wave integrations. Even fully resourced it stays a general home/IoT automation hub repurposed for commercial PdM: no asset-criticality scoring, no health-score modeling, no rolling-regression forecaster, and BACnet remains community-maintained rather than officially supported at any resource tier. For genuine commercial-BMS integration, a purpose-built OSS platform with native BACnet/Modbus/KNX support (e.g. openHAB, OpenRemote) would be the more apt "unconstrained" comparison — outside the scope of this specific HA+Node-RED evaluation.

## Migration cost

**Low-to-medium** for Node-RED alone as an optional glue/automation-authoring layer (drop-in Docker container, Apache 2.0, talks to Postgres/Modbus/MQTT via nodes, no schema migration). **Medium-to-high** for adopting full Home Assistant: reconciling HA's entity/recorder model with the canonical TimescaleDB store, vetting or forking a community BACnet integration to a corporate-support standard, and re-deriving/duplicating the existing deterministic rule engine's logic inside HA's automation system (or accepting two divergent rule systems).

## Recommendation

**Stay custom** for the core ingestion/prediction/dispatch path — Pulse's FastAPI + APScheduler + Postgres/TimescaleDB already does this with zero added services and one auditable rule engine; HA+Node-RED would either duplicate or fragment that. **Not applicable** as a wholesale platform replacement given the BACnet gap and the entity/recorder-DB duplication risk. Node-RED alone could be revisited later purely as a technician-facing visual mapping/integration tool if onboarding many heterogeneous field protocols becomes the bottleneck — defer trigger: when hand-writing Python adapters for each new device/protocol is visibly slower than wiring a Node-RED flow, and only ever for the ingestion/normalization layer, never for prediction or alerting logic, which must stay in Pulse's own auditable rule engine.

## Sources

- https://www.home-assistant.io/installation/
- https://www.home-assistant.io/installation/linux
- https://nodered.org/docs/getting-started/raspberrypi
- https://www.home-assistant.io/integrations/modbus/
- https://community.home-assistant.io/t/bacnet-support/12290
- https://www.home-assistant.io/integrations/flexit_bacnet/
- https://www.home-assistant.io/developers/license/
- https://github.com/node-red/node-red/blob/main/LICENSE

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[openremote-as-a-fastapi-backend-replacement]] [[mqtt-broker-choice-mosquitto-vs-emqx]]
