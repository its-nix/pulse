# 0001 — Live cloud demo on a single Hostinger VPS

Date: 2026-07-08
Status: accepted

## Context

The v0.1 MVP must be demoable to prospective corporate clients (per PRD AU-2026-054).
Three demo form factors were considered:

- **A. Cloud-hosted, always-on demo environment** — real backend pipeline running
  continuously against a simulated branch fleet; shareable as a link; security
  features are demonstrable, not just claimed.
- **B. Laptop-local docker-compose stack** — cheap but fragile in front of clients,
  not shareable, security posture reduced to slides.
- **C. Staged frontend with fake backend** — fastest, but collapses under any client
  scrutiny; this was effectively the previous MVP's failure mode.

The previous implementation targeted GKE/Kubernetes with a heavyweight stack
(Kafka + Kafka Connect + Schema Registry + ThingsBoard + TimescaleDB), which was
never fully wired end-to-end.

## Decision

Build option A: an always-on demo environment hosted on a **single Hostinger VPS**,
with a live scenario-trigger mechanism (demo control panel) so a presenter can start
an equipment-degradation Scenario during a client meeting and show the full pipeline
react: measurements trend → health score drops → alert fires with prediction →
push/notification channels deliver.

## Consequences

- The backend must be genuinely functional end-to-end (ingestion → storage →
  scoring/alerting → API → UI); no facades.
- Infrastructure choices must fit a single VPS budget (RAM/CPU), which rules out the
  previous Kafka+ThingsBoard footprint and pushes toward a lean, self-contained stack.
- We own the full security hardening surface of a public-facing host (TLS, firewall,
  auth, secrets, backups) — no managed-cloud security primitives to lean on. Security
  is part of the product demo for corporate clients, so this is a feature, not only a cost.
- Demo availability is a single point of failure; the stack must restart cleanly
  (systemd/compose restart policies) and be rebuildable from the repo.
