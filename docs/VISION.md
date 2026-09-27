# Pulse — Vision and 12-Month Roadmap

**Owner:** Lior · **Written:** 2026-09-28 · **Horizon:** to 2027-09 · **Review:** monthly, and whenever a milestone is hit or missed

This is the document that decides what gets worked on. If a task does not serve
a phase below, it waits. Business context (who Nix is, why Hapoalim is the bet)
lives in the company KB: `ventures/Pulse.md`, `company/Current Bet.md`,
`clients/Poalim Center PdM PoC.md` in `Lior-Nis/nix-kb`. This doc links to it and
does not repeat it.

## North star

**Pulse is the system of record that proves a multi-site operator is maintaining
its buildings, and predicts what fails next.**

Sold through integrators to operators with many similar sites: banks first, then
retail chains, insurers and the like. The first way in is compliance evidence;
prediction is what sets Pulse apart.

## Why this direction

- **The buyer's first need is proof of diligence, not prediction.** Israeli law
  places maintenance obligations on the building owner and presumes an officer
  breached their duty when the corporation offends. The ICP review
  (`docs/research/2026-09-08-icp-persona-calibration.md`) found that an
  exportable audit trail outranks forecast accuracy for the operations buyer.
  This is persona evidence, not a client statement. The pilot is where it gets
  confirmed or refuted.
- **What we sell is explainable output.** Predictions are deterministic, and the
  LLM only narrates them (ADR 0002). Every alert traces to a rule or a trend
  fit. Keep it that way until real data earns a learned model its place.
- **Branches before the flagship.** The Poalim Center is still under
  construction. There are about 200 bank branches operating today, and they
  are the same product repeated, which one person can deliver.

## Where we are (2026-09-28)

- The v0.1 PRD (AU-2026-054) is fully built and deployed, plus the v0.2 situation
  view. **Everything runs on simulated data.** There is no code that reads real
  sensors.
- The demo is reachable only over Tailscale, so no stakeholder can open a link.
- Nothing has moved with Hapoalim since August. There is no contract.
- **One person works on Pulse.** The roadmap is sized for that.

## The roadmap

| Phase | When | Goal | Done when |
|---|---|---|---|
| **0. Restart** | first 2 weeks | Get the relationship moving again | Pilot proposal presented to A-Unite; hardware question asked; public demo link live |
| **1. Get the pilot signed** | now → signature | A paid pilot, with A-Unite as prime contractor | Signed pilot agreement |
| **2. Run the pilot** | 3 months after signature | Show that Pulse works on real branch data | All three success criteria met |
| **3. Roll out** | months 4–12 | Turn the pilot into a contract covering more branches | Signed multi-branch contract |

### Phase 0 — Restart (first 2 weeks)

1. **A one-page pilot proposal**, presented to Arik (A-Unite) before any new code
   is written. Its content is the pilot shape below.
2. **Ask A-Unite which hardware they would install.** That answer decides the
   ingestion adapter. Don't build the adapter until it's known.
3. **A public demo instance** on synthetic data: a demo login or none, and no
   link at all to anything real. It gives the meeting a link to send afterwards.

### Phase 1 — Get the pilot signed

**Commercial shape.** A-Unite is the prime contractor and Nix is its software
subcontractor. A-Unite is presumably already a registered bank supplier, so
this route skips Nix's own supplier registration and the bank's third-party
security review of Nix as a vendor. The price is margin and ownership of the
relationship. Revisit a direct contract when a rollout is large enough to
justify it.

**Pilot shape.** 2 branches, 3 months, a fixed fee that covers at least hardware
and hosting. The price is set with A-Unite. Three success criteria, agreed in
writing before it starts:

1. Real data arrives continuously from both branches.
2. The audit export is used in at least one real internal maintenance review.
3. Facilities staff confirm at least one finding was true and new to them.

**Build while waiting:** a vendor-neutral data-ingestion interface, fed by
replaying output from the synthetic-data generator (`synth/`). When hardware is
chosen, the only new code is a small adapter. The first target is current on
the main panel from one clamp-on sensor, which matches ADR 0003. Compressor
vibration follows in a second step.

### Phase 2 — Run the pilot

- **A separate pilot instance**, not the demo VPS. Per-person accounts with TOTP,
  the audit log on, and access from bank endpoints only as the bank's security
  team approves. **This is where hardening starts to count.** Until then, don't
  spend time on it.
- An adapter for A-Unite's chosen hardware, plugged into the ingestion interface.
- Track the three success criteria from week one, not at the end.

### Phase 3 — Roll out (months 4–12)

- Turn the pilot into a contract covering more branches.
- A second customer only if it comes through A-Unite's other clients. No
  separate sales effort.
- The Poalim Center stays on the horizon, not on the roadmap.

## Triggers and checkpoints

| When | Check | If it fails |
|---|---|---|
| **Pilot signed** | — | Bring the team back in, or hire. This is the one point where capacity grows. |
| **2027-01-31** | Has A-Unite put the pilot proposal in front of the bank? | Bring the bet review forward from June. |
| **2027-06-30** | Is a pilot signed? | Formal review of the bet (`company/Current Bet.md`). |

## Not now

Each of these waits until the roadmap gives it a reason:

- **Research without real data:** synthetic pretraining, benchmark work, the
  NILM literature survey. Research goes ahead only if it improves what a pilot
  branch will see. The synthetic-data generator stays, as a demo data source and
  as test input for the ingestion interface.
- The marketing site.
- PRD Phase B (§12): photos and signatures, PDF reports, SLA export, contractor
  portal, procurement integration, elevators/doors/fire systems.
- A native mobile app.
- The Poalim Center build-out.
- Security hardening of the demo, beyond keeping it free of anything real.

## How this doc is used

- **Agents:** before starting a task, check it against the roadmap. If it serves
  no phase, or it is on the Not now list, say so and get Lior's go-ahead before
  starting it.
- **Changing it:** a dated entry in the log below, stating what changed and why.
  Don't rewrite history.

## Change log

- **2026-09-28** — First version, from a question-by-question review session
  with Lior.
