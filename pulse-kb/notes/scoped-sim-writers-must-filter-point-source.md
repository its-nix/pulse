---
type: gotcha
domain: engineering
tags: [ingest, provenance, simulator, demo]
author: Lior-Nis
created: 2026-09-28
status: draft
---

# Scoped Sim Writers Must Filter Point Source

The ingestion spec's §5 rule says each monitoring point has exactly one kind
of writer. `run_tick`, `backfill` and the demo-reset delete all filter on
`source = 'sim'`. `app.demo.autopopulate._emit_scenario_readings` did not. It
wrote readings for **every** point of the scenario's equipment, using
`ON CONFLICT DO UPDATE`, so it could overwrite replay or device readings if a
storyline landed on equipment that had them. It also picked branches without
checking whether they had ingest points.

Fixed in two places (2026-09-28): the branch pick skips any branch with a
non-`sim` point, and the writer itself only selects `sim` points. There is a
regression test for each.

Rule of thumb: grep any new writer to `readings` (and any delete from it) for
a `MonitoringPoint.source` filter at the write itself. A caller-level guard
(like the branch skip) protects one call path; the filter protects them all.
It matters because `map-point --equipment` can put an ingest point on
simulated equipment.

Related: [[wall-clock-due-replay-self-heals-a-live-feed]],
[[variance-recipe-by-id-makes-contiguous-id-tests-flaky]].
