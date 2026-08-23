---
type: gotcha
domain: engineering
tags: [health-score, scoring, dashboard, ux]
task: "https://app.todoist.com/app/project/pd-m-6fgvxVQFfWgch77x"
author: RamiBarNis
created: 2026-08-23
status: evergreen
---

# Health Band Can Hide An Open Critical Finding

A branch can score `green` while a critical finding is open on one of its
machines. The weighted average in `scoring/health.py` dilutes a single system's
`-30` across the other three systems' weights, and `band()` only looks at the
resulting number.

Worked example — a `medium` branch with one warning on HVAC, one **critical** on
electrical, one warning on UPS, environment clean:

```
hvac        100 - 12 = 88   x 0.35 = 30.80
electrical  100 - 30 = 70   x 0.25 = 17.50
ups         100 - 12 = 88   x 0.25 = 22.00
environment 100      = 100  x 0.15 = 15.00
                              total = 85.30  -> band() -> "green"  (cut-off 85)
```

Green by 0.3 of a point, with an open critical.

The formula is not wrong — it implements PRD §9.1 as specified, and the
deductions restore when the violation closes. What is wrong is any screen that
treats the band as the whole message. That was survivable while every role could
drill from a branch down to the machine and see the red tile. It stops being
survivable in a view that **ends** at the branch level, which is what the
role-scoped dashboard proposal (`docs/ux/2026-08-23-role-scoped-dashboard.md`)
puts in front of a regional manager.

Two things follow:

- **Never present a band alone as "this branch is fine."** Carry the open
  critical count next to it, or floor the band so an open critical cannot be
  green.
- A floor is one condition in `band()`, but it is not free: it also moves the
  inputs to `national_score` banding and to the `priority_branch_ids` ordering
  that the situation view's scope-items sort on.

The same dilution applies one level up: `national_score` is a size-weighted mean
of branch scores, so a national band is two averages away from the finding that
caused it.

Related: [[pdm-prd-au-2026-054]], [[deterministic-prediction-engine]]
