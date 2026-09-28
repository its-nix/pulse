---
type: finding
domain: product
tags: [icp, persona, ux, demo, audit, forecasting, savings]
task: "6hGrHHG8JrjF3Xjx"
author: Lior-Nis
created: 2026-09-27
status: draft
---

# ICP Review Found Discarded Computation Not Narrative Dilution

The demo-redesign task assumed a **narrative-dilution** problem: three buyers'
stories interleaved on one screen, so each buyer tunes out two-thirds of it. The
calibrated persona run on 2026-09-08 ([[icp-persona-method]]) did not bear that
out. Only the economic sign-off persona mentioned the tab structure, and it was
not their main complaint. The hypothesis is **weakened, not dead**: re-sequencing
may still help someone who opens a share link with nobody presenting.

What the personas did point at: **places where the system already computed
something a buyer needs and dropped it before it reached the screen.** Six such
gaps were verified in code and closed in PR #15:

| Gap | What was being discarded | Who asked |
|---|---|---|
| Forecast confidence | Regression R² stored in finding details since Plan 5, dropped by the API | operations champion |
| Audit trail | `audit_log` written since Plan 9, no human-facing view | operations champion |
| Audit export | No exportable record of diligence (CSV, UTF-8 with BOM for Hebrew in Excel) | operations champion |
| Health band | Bands mapped only to colours, with no difference in action | operations champion |
| Savings method | The additive model's components were never shown | economic sign-off |
| Isolation badge | A permanent claim with nothing behind it; now opens a panel showing what is and isn't isolated | all three (the only unanimous point) |

## Why it matters

- **Check what's already computed before building something new.** Five of the
  six fixes needed no new modelling, only plumbing to the screen.
- For the operations buyer, **proof of diligence outranks prediction accuracy.**
  Israeli law places maintenance duties on the owner and presumes an officer
  breached their duty when the corporation offends
  ([[icp-operations-champion-persona]]).

## Limits

This is persona output, not a client view. The personas judged a written
description of a static mockup, not the running product, and calibration rests
on a single known client reaction. Next step: have the personas review the
deployed app with these fixes in place.

Full record: `docs/research/2026-09-08-icp-persona-calibration.md`, write-up
`docs/research/2026-09-08-synthetic-buyers-method.html`.

Related: [[icp-persona-method]], [[icp-security-gatekeeper-persona]], [[icp-economic-signoff-persona]]
