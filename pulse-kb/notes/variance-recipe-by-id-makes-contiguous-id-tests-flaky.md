---
type: gotcha
domain: engineering
tags: [testing, demo, flaky-test]
author: Lior-Nis
created: 2026-09-28
status: draft
---

# Variance Recipe By Id Makes Contiguous Id Tests Flaky

`app.demo.variance._recipe_for` chooses a branch's findings from
`branch_id % 25`. Only residues 21–24 get any findings. Branch ids come from a
Postgres sequence that is not reset between tests (TRUNCATE without
`RESTART IDENTITY`), so a test that marks a contiguous block of 20 ids as
"excluded" can leave a block of sim-only ids that misses 21–24 entirely. It
then seeds nothing and fails, depending on which tests ran first.
`test_ingest_cli.py` followed by `test_fleet_variance.py` reproduced it.

Fix: exclude **alternate** ids (`branches[0::2]`). Twenty ids spaced 2 apart
cover residues spaced 2 apart mod 25, and the five missed residues can never
include all of 21–24.

The general lesson: any assertion on id-derived behavior must hold for every
starting id, not just the one a fresh database happens to give.

Related: [[scoped-sim-writers-must-filter-point-source]].
