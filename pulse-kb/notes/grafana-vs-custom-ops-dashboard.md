---
type: finding
domain: engineering
tags: ["tech-stack", "build-vs-buy", "single-vps", "grafana", "observability", "adopt-now"]
author: Lior-Nis
created: 2026-08-21
status: evergreen
sources: ["https://grafana.com/docs/grafana/latest/setup-grafana/installation/", "https://community.grafana.com/t/hardware-requirements-for-a-grafana-server/2853", "https://grafana.com/docs/grafana/latest/datasources/postgres/", "https://grafana.com/docs/grafana/latest/setup-grafana/installation/docker/", "https://grafana.com/docs/grafana-cloud/send-data/metrics/metrics-prometheus/prometheus-config-examples/docker-compose-linux/", "https://github.com/Lior-Nis/pulse/pull/9"]
---

# Grafana vs Custom Ops Dashboard

## Current state

Pulse's `deploy/docker-compose.yml` runs exactly 3 services today — `db` (timescaledb/timescaledb:latest-pg16), `backend` (FastAPI), `caddy` (serves the prebuilt React/TS/Vite bundle + reverse-proxies, loopback-only, tailnet-only via `tailscale serve`) — on the single 8GB VPS, no memory limits declared on any service. There is **no internal ops/monitoring dashboard of any kind today** (no Prometheus, no metrics endpoint, no admin panel for ingestion rates/job health) — "staying custom" would mean building one from scratch, not maintaining an existing one. The client-facing React PWA is a separate concern, out of scope here.

## Constrained pick (fits the 8GB VPS)

**Grafana OSS** (`grafana/grafana`) as a single additional container in the existing docker-compose, pointed at the existing TimescaleDB via Grafana's built-in PostgreSQL data source (no Prometheus, no new pipeline). Grafana's own docs state a bare-minimum floor of 512MB RAM/1 CPU core to run the server, and a Grafana core-team engineer states it "can run very quickly on 250mb RAM and a single core" for typical small deployments — a rounding error against an 8GB VPS already hosting Postgres+FastAPI+Caddy. Critically, Grafana ships the **PostgreSQL data source pre-installed** (no plugin), with a **TimescaleDB toggle** that enables `time_bucket()`-aware query building ([grafana.com/docs/grafana/latest/datasources/postgres/](https://grafana.com/docs/grafana/latest/datasources/postgres/)) — so it can query Pulse's existing TimescaleDB directly for ingestion rates, rule-engine run history, forecast job timestamps, etc., with zero new metrics pipeline, zero Prometheus/exporter containers, and zero app code changes. Single additive, fully reversible (`docker compose rm grafana`) container. SQLite (Grafana's default metadata store) is explicitly fine for "small evaluation instances" per Grafana's own docs, matching this deployment's scale.

## Unconstrained pick (best-in-class regardless of footprint)

Still Grafana as the visualization layer, but paired with the full self-hosted observability pipeline Grafana Labs itself documents for host-level monitoring: **Prometheus + node-exporter (+ cAdvisor for per-container stats, + optionally an app `/metrics` endpoint via prometheus-fastapi-instrumentator)** — or Grafana Cloud's managed LGTM stack if self-managed storage/HA is unwanted. The tool doesn't change — Grafana is best-in-class regardless of footprint. What changes is pipeline completeness: business-table data in TimescaleDB cannot show VPS-level or per-container resource contention — only an OS-level scraper can. The unconstrained version answers a strictly larger question (host/container health, not just app-level ingestion metrics) at the cost of 2-3 more containers and an ongoing scrape-config to maintain.

## Migration cost

**Low.** There is no existing custom ops dashboard to migrate away from — greenfield, not rip-and-replace. Adopting the constrained pick is one new service block, one data-source config pointed at the existing `db` service, and a handful of dashboard panels — no schema changes, no backend code changes, fully reversible. Stepping up to the unconstrained pick is Low-to-Medium: 2-3 more service blocks + a `prometheus.yml` scrape config, and only touches backend code if app-level (not just OS-level) metrics are wanted.

## Recommendation

**Adopt now (constrained pick only):** add Grafana OSS as a single container reading the existing TimescaleDB directly. Cost is near-zero (~250MB RAM, one docker-compose block, fully reversible, no app changes) and the payoff is real for a client-demo system where knowing ingestion/forecast-job health matters. **Defer** the unconstrained pick's extra pieces (Prometheus + node-exporter + cAdvisor) — trigger: an actual incident where business-table data in Postgres doesn't explain a slowdown/crash (VPS memory/disk contention undiagnosable from app data), or the deployment grows past a single demo VPS. Building a bespoke custom ops dashboard instead of Grafana is not recommended at any scale here — more engineering time than the near-zero-cost Grafana container it'd replace, for strictly less capability.

## As built (2026-08-22, PR #9, merged)

The constrained pick shipped exactly as recommended and the note is promoted to evergreen on that basis.

- `grafana/grafana-oss:13.0.2` as a fourth service in `deploy/docker-compose.yml`, `depends_on: db` healthy, `restart: always`, `read_only: true` with tmpfs for `/var/log/grafana` and `/tmp`; SQLite metadata on the `grafana_data` named volume.
- Data source provisioned from `deploy/grafana/provisioning/datasources/timescaledb.yml` against the existing `db` service using `POSTGRES_PASSWORD`; dashboards, alerting and plugins provisioning dirs are present but empty.
- Reached at `/grafana/` through Caddy `handle_path` (prefix stripped), tailnet-only like everything else. New env vars: `GRAFANA_ADMIN_PASSWORD` (required) and `GRAFANA_ROOT_URL`.
- Verified end-to-end on the live stack: login, data source health check, full `/grafana/` route.
- Two gotchas hit during the build are in [[grafana-13-plugin-preinstall-breaks-read-only-container]].
- Still deferred per the recommendation above: Prometheus, node-exporter, cAdvisor. No dashboards have been authored yet; the panels for ingestion rate and forecast-job health are the obvious first ones.

## Sources

- https://grafana.com/docs/grafana/latest/setup-grafana/installation/
- https://community.grafana.com/t/hardware-requirements-for-a-grafana-server/2853
- https://grafana.com/docs/grafana/latest/datasources/postgres/
- https://grafana.com/docs/grafana/latest/setup-grafana/installation/docker/
- https://grafana.com/docs/grafana-cloud/send-data/metrics/metrics-prometheus/prometheus-config-examples/docker-compose-linux/

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]], [[grafana-13-plugin-preinstall-breaks-read-only-container]]
