---
type: decision
domain: engineering
tags: ["tech-stack", "decision", "single-vps", "timescaledb", "influxdb", "sanity-check"]
author: Lior-Nis
created: 2026-08-21
status: draft
sources: ["https://www.tigerdata.com/docs/about/latest/timescaledb-editions", "https://www.tigerdata.com/legal/licenses", "https://github.com/timescale/timescaledb-docker/blob/main/README.md", "https://www.influxdata.com/blog/influxdb3-open-source-public-alpha/", "https://docs.aws.amazon.com/timestream/latest/developerguide/core-and-enterprise-versions.html", "https://docs.influxdata.com/influxdb3/enterprise/admin/license/", "docs/adr/0001-live-cloud-demo-on-single-vps.md"]
---

# TimescaleDB vs InfluxDB for Pulse

## Current state

Already decided and running: PostgreSQL/TimescaleDB is Pulse's single database, on the single 8GB VPS, holding both relational domain data (buildings, assets, users, alerts) and hypertable telemetry, queried by the deterministic rule engine and rolling-regression forecaster via plain SQL. Confirmed in CLAUDE.md and `docs/adr/0001-live-cloud-demo-on-single-vps.md`. This check found **no reason to reopen the decision.**

## Constrained pick (fits the 8GB VPS)

**TimescaleDB** (as a PostgreSQL extension, current setup) — Community Edition (Tiger Data License), not the Apache-2 subset. It's the same process/binary Pulse already runs — zero added container, zero added footprint. TimescaleDB's own docs cite 4-8GB RAM as sufficient for small/dev workloads ([timescaledb-docker README](https://github.com/timescale/timescaledb-docker/blob/main/README.md)), well within budget. Running it as one Postgres instance lets FastAPI do relational JOINs between telemetry hypertables and domain tables (asset thresholds, maintenance history, building metadata) in a **single auditable SQL query** — exactly what a deterministic, explainable rule engine needs. Note: compression, continuous aggregates, and retention policies (all things a PdM trend forecaster wants) require the Community Edition, licensed under the Tiger Data/Timescale License (TSL) — source-available and free to self-host as long as Pulse doesn't resell TimescaleDB itself as a hosted DBaaS, which it doesn't ([tigerdata.com/legal/licenses](https://www.tigerdata.com/legal/licenses)).

## Unconstrained pick (best-in-class regardless of footprint)

**TimescaleDB — same as the constrained pick. Not InfluxDB.** InfluxDB's best-in-class niche is extreme write-throughput/high-cardinality tag-based metrics at hyperscale (observability/APM-style workloads) — not Pulse's shape. Pulse needs SQL joins between time-series and relational config data; splitting those across two database technologies would be a strict regression regardless of hardware budget. Worse, **InfluxDB 3 Core** (the current GA open-source edition, MIT/Apache-2) is explicitly "optimized for querying short ranges of time… typically around 3 days" and excludes compaction and "historical query capability" — per AWS's own Timestream-for-InfluxDB-3 docs, those require **InfluxDB 3 Enterprise**, which is commercially licensed (Trial/At-Home-hobbyist/Commercial tiers only). A rolling-regression trend forecaster needs weeks-to-months of sensor history, which Core structurally can't serve well and Enterprise would require a paid license Pulse doesn't need. (Older InfluxDB 1.x/2.x don't have this limitation, but adopting a legacy line for a new build makes no sense, and it still forces a second database with no relational joins.)

## Migration cost

**Not applicable** — the unconstrained pick is identical to the current stack, so there is no migration to estimate. (If forced to migrate to InfluxDB anyway: HIGH — new ingestion path/line protocol, rewritten queries in InfluxQL/SQL-via-FlightSQL instead of plain SQL, loss of relational JOINs requiring app-side stitching, and likely a forced Enterprise license purchase for the historical-query depth the forecaster needs.)

## Decision

**Stay custom / settled, out of scope for reconsideration.** TimescaleDB was and remains the correct call for Pulse's single-VPS, SQL-native, auditable-rule-engine architecture. Revisit only if a future requirement genuinely can't be served by TimescaleDB — e.g. Track 2 NILM's raw 8kHz waveform capture (à la Verdigris) turns out to need ingestion/cardinality characteristics beyond what a tuned hypertable handles well; at that point, benchmark hypertable compression/ingest rates against real NILM sample volumes before considering a second time-series store, rather than adopting InfluxDB from documentation alone.

## Sources

- https://www.tigerdata.com/docs/about/latest/timescaledb-editions
- https://www.tigerdata.com/legal/licenses
- https://github.com/timescale/timescaledb-docker/blob/main/README.md
- https://www.influxdata.com/blog/influxdb3-open-source-public-alpha/
- https://docs.aws.amazon.com/timestream/latest/developerguide/core-and-enterprise-versions.html
- https://docs.influxdata.com/influxdb3/enterprise/admin/license/
- docs/adr/0001-live-cloud-demo-on-single-vps.md

Related: [[pulse-tech-stack-recommendations-vs-open-source-alternatives]] [[nilmtk-nilmtk-contrib-for-track-2-nilm]]
