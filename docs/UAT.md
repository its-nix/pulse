# UAT — PdM v0.1 acceptance checklist

Runnable acceptance checklist mirroring spec §11 / PRD §11, meant to be
exercised against the live demo instance before each client meeting. Each
item lists what it verifies, the exact steps to exercise it, the expected
result, and how to verify that result. **Result columns are intentionally
left blank** — a UAT run fills them in with the observed outcome (pass/fail
+ evidence: screenshot, timestamp, or query output) as it happens.

Credentials for the demo instance (username/password/TOTP secrets per role)
are provisioned by `backend/app/seed.py` and recorded in the deploy runbook
handed to the operator — not reproduced here since this file is committed to
the repository.

Legend for the **Result** column when filled in: ✅ pass · ❌ fail (note
what broke) · ⚠️ pass with caveat.

---

## 1. Five screens render their full field set, correctly, in RTL

| # | What | Steps | Expected | How to verify | Result |
|---|------|-------|----------|----------------|--------|
| 1.1 | Overview screen (national KPIs, map, recent alerts) shows every PRD §3 field | Log in as a national manager (full visibility). Open the Overview tab. | National branch count, health-score distribution/map, recent-alerts feed, and the realized-savings KPI are all present and populated (not placeholder/zero unless genuinely zero). Page is `dir="rtl"`, all Hebrew text renders right-to-left with no mirrored/garbled glyphs, no text overflowing its container/card at standard viewport widths. | Visual inspection + Playwright/manual screenshot; check `document.dir === "rtl"` and no horizontal scrollbar on cards. |  |
| 1.2 | Branch screen shows every PRD §4 field | From Overview, drill into any branch. | Branch header, live current chart (2s cadence, no entry animation), equipment list, health score breakdown, and the work-plan module (day strip) all render with real data for that branch. RTL, no overflow. | Visual inspection; confirm live chart updates without a full page reload. |  |
| 1.3 | Alerts screen shows every PRD §5 field | Open the Alerts tab as a role with alert visibility. | Alert cards show title, severity, narration (`explanation`/`recommended_action`), affected equipment/branch, opened timestamp, and status; filters (severity/status/branch) work. RTL, no overflow, no clipped Hebrew text on long narrations. | Visual inspection; toggle each filter and confirm the list changes accordingly. |  |
| 1.4 | Insights screen shows every PRD §7 field | Open the Insights tab as a national/regional manager. | AI-Insight cards show category, title, body, and a ₪ value with underlying figures; a card can be dismissed or converted to a service call. RTL, no overflow. | Visual inspection; dismiss one card and confirm it disappears; convert one and confirm a work order + linked audit row appear. |  |
| 1.5 | Energy screen shows every PRD §8 field | Open the Energy tab. | National KPI row (today's kWh vs. yesterday, YTD ₪ savings + % vs baseline, waste-branch count, correction-potential ₪/year), a branch consumption profile, and the size-normalized branch comparison all render with real data. RTL, no overflow. | Visual inspection; cross-check with item 8 below (two-numbers agreement). |  |
| 1.6 | Performance budget | Load the app fresh on the tailnet; switch tabs. | First load under ~3s; tab switch under ~1s. | Browser network panel / stopwatch, on the tailnet (not localhost). |  |

## 2. The money-path — scenario to closed work order (spec §6)

| # | What | Steps | Expected | How to verify | Result |
|---|------|-------|----------|----------------|--------|
| 2.1 | End-to-end alert-to-closure chain | As a national/regional manager, trigger a Scenario from the demo panel (e.g. bearing wear, compressor 2) with time-warp. Watch it through: Finding → Alert (narrated) → health score drop → notification → open a service call ("פתח קריאת שירות") → work order appears in the branch day-strip, auto-assigned, red AI tag, linked to the alert → log in as the assigned technician → confirm only assigned work is visible → start the work order → close it with execution notes. | Every step in the chain completes without manual DB intervention; the work order is bidirectionally linked to the alert; closing requires non-empty execution notes; the alert's `closed_reason` reflects `work_order` closure (not a stale revival); health score recovers after closure; the realized-savings KPI increments by the alert-severity's avoided-cost figure. | Watch the UI live; after closure, query `audit_log` for the full chain (login → threshold/finding → alert opened → service call created → status transitions → alert closed) and confirm every step has a row. |  |

## 3. Alert toast latency (≤10s, spec §11.2)

| # | What | Steps | Expected | How to verify | Result |
|---|------|-------|----------|----------------|--------|
| 3.1 | Toast arrives within 10 seconds of the threshold crossing | With a browser session open on any screen, force a threshold crossing (lower a `warning`/`critical` threshold via the national manager's threshold API/UI, or run a Scenario). Note the wall-clock time the crossing tick fires (visible in backend logs / the tick that writes the crossing reading). | A toast notification appears in the open session within 10 seconds of that tick. | Timestamp the crossing tick and the toast's appearance (browser devtools Network/WS frame timestamp); subtract. |  |
| 3.2 | Toast fires across all currently-open sessions | Repeat 3.1 with two browser sessions open (e.g. two roles/tabs) that are both in scope for the alert (matching region). | Both sessions toast, not just one. | Observe both windows side by side. |  |

## 4. Day-strip past / present / future states

| # | What | Steps | Expected | How to verify | Result |
|---|------|-------|----------|----------------|--------|
| 4.1 | Past day shows execution documentation | Open a branch with a work order closed on a prior day. | The day-strip's past-day entry shows the completed work order with its execution notes/closure info, distinguishable from present/future. | Visual inspection of the day-strip; screenshot. |  |
| 4.2 | Present day shows mixed (in-progress + planned + done-today) state | Open a branch with today's work order(s) in varying statuses. | Today's column shows a mix reflecting each work order's actual status (planned/in-progress/done), not collapsed into one state. | Visual inspection; screenshot. |  |
| 4.3 | Future day shows planned-only work | Schedule or observe a work order planned for a future day. | The future-day entry shows it as planned, with no execution data (none exists yet). | Visual inspection; screenshot. |  |

## 5. Health score responds to findings and their closure (spec §9)

| # | What | Steps | Expected | How to verify | Result |
|---|------|-------|----------|----------------|--------|
| 5.1 | Score deducts on a new finding/alert | Note a branch's health score. Trigger a Scenario or force a threshold crossing on that branch's equipment. | The branch's health score (and its rolled-up national KPI) decreases by the amount specified by spec §9.1's worked examples for that finding/severity. | Compare before/after health score values against the §9.1 table. |  |
| 5.2 | Score recovers on closure | Close the work order created from that alert with execution notes. | The health score recovers (the deduction is reversed) once the underlying finding/alert is resolved. | Compare before/after health score values. |  |

## 6. Quiet-hours, grouping/dedup, escalation, mute — with audit logging (spec §6.2)

| # | What | Steps | Expected | How to verify | Result |
|---|------|-------|----------|----------------|--------|
| 6.1 | Critical bypasses quiet hours | Force a critical-severity crossing during the 22:00–06:30 Asia/Jerusalem quiet-hours window (or with the system clock/`now` override used in testing). | Critical notifications dispatch immediately on all channels regardless of quiet hours. | Check `NotificationDelivery`/`OutboxMessage` rows have `status='delivered'`/`'pending'`, not `'queued_quiet_hours'`. |  |
| 6.2 | Warning/info are queued during quiet hours, released after | Force a warning-severity crossing during quiet hours. | `in_app`/`push` deliveries are created with `status='queued_quiet_hours'`; once the maintenance job runs after 06:30, they flip to `pending`/`delivered`. | Query `NotificationDelivery` before and after 06:30 (or after running `release_quiet_hours` manually in a test window). |  |
| 6.3 | Dedup/grouping — sustained activity doesn't spam | Let an alert's underlying finding continue for over an hour without resolving. | The alert does not re-notify more than once per dedup window (~1h) for continued activity; it does re-notify once that window has fully elapsed. | Inspect `NotificationDelivery.created_at` timestamps for the alert; confirm spacing. |  |
| 6.4 | Escalation on unacknowledged critical | Trigger a critical alert; do not acknowledge it for the escalation window (2 hours). | After the window, an `escalation` delivery fires (in addition to the original) to the appropriate recipients. | Query `NotificationDelivery` for `kind='escalation'` rows tied to the alert, timestamped ~2h after `opened_at`. |  |
| 6.5 | Muting an alert suppresses further notification | Mute an alert (or its equipment) via the Alerts screen. | No further deliveries (including escalation) fire for that alert while muted; muting itself is logged. | Query `NotificationDelivery` for no new rows post-mute; query `audit_log` for a `mute` action row. |  |
| 6.6 | Audit logging on every step above | For each of 6.1–6.5. | Every quiet-hours release, escalation, and mute/unmute is present in `audit_log` with actor, action, and relevant entity. | Query `audit_log` filtered by the relevant `action` values and timestamp range. |  |
| 6.7 | Channel Outbox reflects rendered messages | After 6.1/6.2, open the Channel Outbox viewer. | Rendered Hebrew SMS/email content is visible for the delivered rows, matching the alert's severity/content. | Visual inspection of the Outbox viewer. |  |
| 6.8 | Daily/weekly digest delivery | Run the daily-digest job (warning summary) and the weekly-digest job (info summary) — manually trigger for the UAT run rather than waiting for the 07:00 Asia/Jerusalem cron. | A rendered Hebrew digest email is produced per recipient with the period's pending warning/info items; those rows are consumed (no duplicate digest on a second run in the same period). | Inspect the rendered digest output; confirm `digest_pending` rows are cleared. |  |

## 7. Threshold tunability (spec §9.2), live and audited

| # | What | Steps | Expected | How to verify | Result |
|---|------|-------|----------|----------------|--------|
| 7.1 | National manager can tune a threshold live | As a national manager, `PATCH` a parameter's fleet-wide default threshold (or `PUT` a per-equipment override) via the Alerts/threshold UI. | The change takes effect on the next tick — equipment near the new threshold crosses (or stops crossing) accordingly, in front of the client, without a restart. | Watch a branch's alert state change on the tick immediately after the threshold edit. |  |
| 7.2 | Threshold changes are audited | Perform 7.1. | An `audit_log` row records the threshold change: actor, old value, new value, scope (fleet-wide vs. per-equipment). | Query `audit_log` for the `threshold` action immediately after the edit. |  |
| 7.3 | Non-national roles cannot tune thresholds | Attempt the same `PATCH`/`PUT` as a regional manager, technician, or executive. | 403 Forbidden — the route is national-manager-only server-side, not just hidden in the UI. | Direct API call (curl/Postman) with a non-national session cookie. |  |

## 8. The two energy-savings numbers agree

| # | What | Steps | Expected | How to verify | Result |
|---|------|-------|----------|----------------|--------|
| 8.1 | Insights-screen energy card value matches Energy-screen correction-potential | Open the Insights screen and note the ₪ value on the energy-category insight card (off-hours HVAC waste); open the Energy screen and note `correction_potential_ils_year`. | Both figures are computed from the same underlying model (`off_hours_excess_by_branch(...) × 365 × ENERGY_TARIFF_ILS_PER_KWH`) over the same waste branches, so they agree (or differ only by an explainable snapshot-timing gap, e.g. one regenerated overnight and the other computed on read) — never by an order of magnitude or a contradictory sign. | Compare the two displayed ₪ figures side by side; if they differ, check each was computed against the same "day" and branch set before flagging a discrepancy. |  |
| 8.2 | The two numbers are NOT double-counted elsewhere | Compare the Overview screen's realized-savings KPI (alert-driven, monthly) against the Insights-screen energy card. | The two are presented as clearly distinct value streams (maintenance/damage/energy avoided-cost from closed AI work orders vs. fleet-wide energy-waste correction potential) — an insight-converted work order does not also inflate the alert-driven savings KPI. | Convert an energy insight card to a work order; confirm the Overview realized-savings KPI does not increase from that conversion (it is alert-originated work orders only). |  |

## 9. Executive role is view-only everywhere

| # | What | Steps | Expected | How to verify | Result |
|---|------|-------|----------|----------------|--------|
| 9.1 | Executive can view all five screens | Log in as the executive user. | Executive sees the same fleet-wide data as a national manager (Overview, Branch, Alerts, Insights, Energy) — full visibility. | Visual inspection of each screen while logged in as executive. |  |
| 9.2 | Executive cannot mutate anything, server-side | As the executive user, attempt: opening a service call, changing a work-order status, tuning a threshold, muting an alert, dismissing/converting an insight card — via the UI (should be hidden/disabled) and via direct API calls. | Every mutating route returns 403 Forbidden for the executive role; no mutating UI controls are exposed to that role in the first place. | UI inspection (no mutating buttons rendered) + direct API calls with an executive session cookie, expect 403 on each. |  |

## 10. Regional scoping (spec §7.4)

| # | What | Steps | Expected | How to verify | Result |
|---|------|-------|----------|----------------|--------|
| 10.1 | Regional manager sees only their region | Log in as a regional manager. | Overview/Branch/Alerts/Insights/Energy all show only branches in that manager's region; branch counts and KPIs are region-scoped, not fleet-wide. | Compare branch counts/lists against a national manager's view for the same region. |  |
| 10.2 | Regional manager cannot access an out-of-region branch by id | As a regional manager, request a branch-detail endpoint for a branch id outside their region directly (URL/API). | 404 (not 403 — scoped-branch lookups return the same 404 for "doesn't exist" and "out of scope", per the codebase's documented pattern), not the branch's data. | Direct API call with a known out-of-region branch id. |  |
| 10.3 | Technician sees only assigned work | Log in as a technician. | Only work orders assigned to that technician are visible — no fleet-wide or even branch-wide view. | Visual inspection of the technician's view. |  |

## 11. Login + mandatory 2FA

| # | What | Steps | Expected | How to verify | Result |
|---|------|-------|----------|----------------|--------|
| 11.1 | Login requires both password and TOTP | Attempt login with a correct password but no/wrong TOTP code. | Login fails — password alone is never sufficient. | Attempt login with valid password + invalid TOTP code; expect 401. |  |
| 11.2 | Lockout after repeated failures | Attempt login with a wrong password 5 times for the same account. | The account locks for 15 minutes (423 response); a 6th attempt with the *correct* credentials is also rejected while locked. | Attempt 5 failed logins, then one correct one; expect 423 (or the locked-reason response) until the lockout window passes. |  |
| 11.3 | Login lockout is audited | Perform 11.2. | `audit_log` records `login_failed` rows (with reason) for each failure and a `login_locked` row on the 5th. | Query `audit_log` for the account/time range. |  |

---

## Notes for the UAT operator

- Run this against the live tailnet demo instance, not a local dev box, for
  items that depend on real TLS/session-cookie behavior (§3 transport,
  §11.1–11.2 login) or on measured latency (§3).
- Several items (money-path, day-strip, quiet-hours/escalation) are easiest
  to exercise via the demo panel's Scenario library and time-warp, which
  compresses simulated-day timelines into a live meeting's timeframe.
- Where a step requires direct database/API inspection (audit-log queries,
  direct API calls to test RBAC), that is intentional — this checklist is
  meant to prove server-side enforcement, not just that the UI hides the
  right buttons.
