# Role-scoped situation view — UX proposal

**Status:** proposal, not a plan. Nothing here is implemented.
**Author:** RamiBarNis (Arik) · Todoist task 10, *Research about the UI of the
dashboard. improve the UX*
**Mock:** [`mock-role-scoped-dashboard.html`](mock-role-scoped-dashboard.html) —
open it in a browser, it is standalone and has no backend. The role switch is
functional: it changes the screen, not just which buttons are greyed out.
**Baseline:** `main` at `831d10f`.

---

## The change

The shipped situation view renders the same screen at every level and lets a
role's *scope* decide which rows it contains. This proposal makes the **level
itself** a property of the role:

| Role | Lands on | Deepest level it may reach | Why |
|---|---|---|---|
| Regional manager | `region:<his>` | **`branch:<id>`** | He answers for whether a branch runs. He does not run a machine. |
| **Branch operations manager** *(new)* | `branch:<his>` | `equipment:<id>` | One branch, all of its machines, and he is who opens a machine to a technician. |
| Technician / contractor | `mywork` | `equipment:<id>`, **granted machines only** | Only the machines someone opened to him. |
| National manager | `national` | `equipment:<id>` | Unchanged. Still the only role that edits thresholds. |
| Executive | `national` | `branch:<id>` | Read-only; a machine is below his altitude. |

So a regional manager's screen is a **list of branches with a light and a
score, and no machine name anywhere on it**. A branch operations manager's
screen is the machine grid that already exists. A technician's screen is that
same grid filtered to what he was granted.

## What this costs, honestly

Three of the four asks below are small. One is a migration. But the reason to
read this section first is that **two of them are correctness bugs the current
architecture already has** — they only become visible when a role is capped.

### G4 — there is no branch-level role

`migrations/1ed6390ef475` creates the `role` enum with exactly four values:

```
'national_manager', 'regional_manager', 'technician', 'executive'
```

and `User` carries `region` (nullable `String(32)`) and **no `branch_id`**. A
"branch operations manager" is not expressible today — not as a role, and not
as a scope, because there is nothing to scope him *to*.

**Ask:** a fifth enum value plus a nullable `User.branch_id`, and a
`_role_default` branch returning `Scope(level=BRANCH, branch_id=user.branch_id)`.
`region_filter` needs the matching predicate so the identical-404 invariant in
`resolve_branch_ids` still holds for him.

*Open question for you:* does this role exist at the customer, or is
"branch operations manager" really a regional manager with one branch? If it is
the latter, G4 collapses into "regional managers may have a `branch_id`" and
gets much cheaper.

### G5 — the scope grammar has no per-role ceiling

`situation/scope.py::parse_scope` accepts `equipment:<int>` from **any**
authenticated role, and `_scoped_equipment_branch_id` filters on
`region_filter(user)` only. Today that is harmless, because every role is
allowed at every level. The moment a role is supposed to stop at the branch,
the stop has to be enforced here — a UI that hides the grid is bypassed by
typing the URL.

**Ask:** a `max_level` per role, enforced at the same chokepoint, returning the
same 404 as a nonexistent id. Not a 403: a 403 would leak that the equipment
exists and the user merely lacks permission, which the module docstring
already goes out of its way to avoid for out-of-region ids.

### G6 — visibility has no per-machine resolution

A technician's `mywork` resolves through `_mywork_branch_ids`: *branches* that
have an open work order assigned to him. That is branch resolution, not machine
resolution — and it cannot be narrowed to a machine, because `work_orders` has
no `equipment_id` (that is the pre-existing G2). So "the operations manager
opens one machine to a technician" has nowhere to live.

**Ask:** an `equipment_grant` table — `equipment_id`, `user_id`, `granted_by`,
`ends_at`, `reason`. This is deliberately the shape of `MuteRule`, which
already hangs off equipment, already requires a reason, already carries an
expiry and a creator, and is already audited. The precedent exists; only the
noun is new.

Alternatively: land G2 (`work_orders.equipment_id`) and derive the grant from
the assigned work order. Cheaper, but it forces every visit to be a work order,
which is wrong for "go look at this and tell me what you think".

### G7 — a green branch can hide an open critical finding

This one is not about roles. It is a bug that the role cap *exposes*.

Take `סניף רחובות ב׳` in the mock — a real `medium` composition from
`simulator/topology.py`, with three machines carrying findings:

| System | Open findings | Score | Weight |
|---|---|---|---|
| HVAC | 1 warning (compressor bearing trend) | 88 | 0.35 |
| Electrical | **1 critical** (phase L2 96.8%, panel 78.2 °C) | 70 | 0.25 |
| UPS | 1 warning (battery impedance +18%) | 88 | 0.25 |
| Environment | none | 100 | 0.15 |

`88(.35) + 70(.25) + 88(.25) + 100(.15) = 85.3` → `band(85.3)` → **green**,
by 0.3 of a point, with a critical electrical finding open.

The formula is right; `scoring/health.py` is doing exactly what PRD §9.1 says.
The problem is the screen built on top of it. Until now that was survivable,
because anyone who saw a green branch could still drill in and find the red
machine. **In a screen that stops at the branch, the band is the entire
message** — and it says the branch is fine.

**Ask:** a floor. An open critical finding drops the branch out of green
regardless of score. One condition in `band()`, and a line in the PRD §3.2
legend. Note that it also changes `national_score` inputs' banding and the
`priority_branch_ids` ordering that plan 10 §88 relies on, so it is not purely
cosmetic — worth a decision rather than a patch.

*The mock computes every score on the page with the ported `SYSTEM_WEIGHTS` /
`DEDUCTIONS` / `band()`, so none of these numbers are hand-written and none of
them can drift from the backend by accident.*

## The consequence nobody will like

`notify/engine.py` routes a machine alert to the **regional manager** for that
region, and he is the one who opens the service call. If he can no longer see a
machine, he is being paged about something he cannot act on.

Two coherent answers, and this proposal does not pick one:

1. **The action moves down.** Machine alerts route to the branch operations
   manager; the regional manager gets a branch-level digest and an escalation
   path. This is what the mock draws (his only action on a branch is
   *"פנה למנהל התפעול"*, and it is tagged as a mechanism that does not exist).
2. **The cap is softer than stated.** The regional manager's *default* screen
   is branch-level, but an alert notification deep-links him past the cap to
   the one machine it concerns. Cheaper, keeps the routing, and G5 becomes
   "cap the browsing, not the deep link".

Answer (2) is probably the right product answer and the wrong security answer;
it needs the deep link to be scoped to that alert's equipment and nothing else.

## What is unchanged

- The machine screen itself (nameplate, findings with evidence, monitoring
  points against thresholds, history, notes, coverage) is exactly the screen
  from the previous round. No data was removed; a level was added above it.
- Colours are still `#059669` / `#EA580C` / `#DC2626` from
  `frontend/src/overview/band.ts`, and the red halo still pulses per PRD §3.2
  and is still suppressed under `prefers-reduced-motion`.
- G1 (`equipment_notes`), G2 (`work_orders.equipment_id`) and G3 (nameplate
  fields) are re-stated in the mock unchanged from the previous round. G1 and
  G2 both got *more* load-bearing here: the note is how an operations manager
  hands context to a technician he just granted access to, and G2 is what makes
  G6 expensive.

## Not validated against a real person

The role split above is derived from PRD §1.2, from the code, and from a
verbal description of how the customer's org actually works. It has **not**
been tested against a real regional manager or a real technician. The two
questions that would most change the design:

1. Does a regional manager, told a branch is red, want the machine — or want a
   name to call? The whole cap rests on the second answer.
2. Who is accountable for a false alarm? That decides who has to see the R²,
   and therefore whether the evidence block belongs on a screen the technician
   sees.

## Design notes

- Palette and type deliberately match the previous mocks so the series reads as
  one body of work. This is **not** the product's design system — the shipped
  frontend is Tailwind v4 and its tokens were not inspected. If this reaches
  implementation, the tokens come from the frontend, not from here.
- Every field or mechanism that does not exist yet is marked in the mock itself,
  in purple, with a `חסר` / `מנגנון חדש` tag. A mock that hides its gaps gets
  approved and then blocks implementation.
- The grants table in the mock is live: toggling a technician there changes what
  the technician role sees. "Role-adaptive" is otherwise an untestable claim.
