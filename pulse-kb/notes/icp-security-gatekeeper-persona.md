---
type: resource
domain: product
tags: [icp, persona, bank-hapoalim, security, compliance, buyer]
task: "6hGrHHG8JrjF3Xjx"
author: Lior-Nis
created: 2026-09-08
status: draft
sources: ["docs/research/2026-09-07-icp-security-gatekeeper-bank-hapoalim.md", "docs/research/2026-09-07-bank-hapoalim-org-and-approval-map.md"]
---

# ICP Security Gatekeeper Persona

One of three buyer personas used to review Pulse product and UX decisions before
they reach a real client. Driven by the `icp-security-gatekeeper` agent. Full
citations live in `docs/research/2026-09-07-icp-security-gatekeeper-bank-hapoalim.md`;
this note is the distilled brief.

Every line below is marked **[C]** confirmed from a primary source or **[I]**
inferred. Flip an [I] to [C] only when a real Bank Hapoalim conversation or
document confirms it, and say where.

## Who they are

**[C]** Information-security and cyber defence sits inside **חטיבת טכנולוגיה
ומחשוב** (Technology and Computing Division), headed since March 2025 by CIO
**Erez Rachmil**, a management-board member. The CISO sits below board level
inside that division.

**[C]** The only primary source naming a CISO is a 2020 press release
(Oded Blattman). No 2025 or 2026 source re-confirms it, and the 2025 annual
report discusses cyber governance at length while naming nobody. **Do not use a
name in a meeting.**

**[I]** In practice the person Pulse meets is more likely a third-party-risk or
supplier-security lead inside that division than the CISO personally, with the
CISO's authority behind them.

## The regime they work under, and its live deadline

**[C]** Bank of Israel Directive **364** (circular ח-06-2799, 18 Nov 2024)
**cancels Directives 357, 361 and 363 outright on 18 May 2026** and replaces all
three with one instrument. Hapoalim's own 2025 report says it "נערך ליישום
הוראת ניהול בנקאי תקין 364". This person is mid-migration right now — it is
their current workload, not background.

**[C]** Vendor security annexes written 2018-2025 still cite 357/361/363.
Quoting those numbers after May 2026 dates you. Speak 364.

## The single most commercially useful fact

**[C]** Directive **359A §8** defines outsourcing as a third party performing,
on an ongoing basis, **material activities from §10 of the Banking (Licensing)
Law**, then carves out in its own words: outsourcing "shall **not** include
contracting for activities such as **installation of electrical, water, and
communication infrastructure**, catering services for staff, physical security
services…".

Predictive maintenance of HVAC, panels and UPS sits inside that carve-out.
Consequence: **no board approval (§12), no prior notification to the Supervisor
(§33), no 21/90-day examination window.**

**[C]** But 364 §5 removes the materiality threshold for the
**information-security** requirements, and the trigger is not materiality, it is
**access to a bank information asset**. Any bank employee logging in makes Pulse
a "third party" under 364.

**So the gate is a full CISO third-party review with no board paper attached** —
slower and more detailed than most vendors expect, and with no executive sponsor
carrying it.

## What they will actually demand

**[C]** All from Directive 364 unless noted:

1. **Personal, non-shared identity** as "a precondition of granting access"
   (§116.1). A shared demo login handed round a meeting is an immediate fail.
2. **MFA** on admin access (§119.1) and on remote access to a critical or
   sensitive asset (§119.2).
3. **Attributable audit trail** carrying "the identity of the accessing entity,
   the source…" (§61.7.1), itself access-restricted and retained (§61.7.3), with
   an anticipated contract clause to **transmit logs to the bank** (§61.7.5).
4. **Joiner/mover/leaver**: access only while a clear business need exists
   (§116.3).
5. **Encryption in transit on "private or public" networks** (§127.3). "It's on
   a tailnet" is not a substitute.
6. **Independent testing** at a **raised cadence precisely because the system is
   outside the bank's control** (§138-139), testers "not involved in the
   development".
7. **Named security owner at the vendor** and **personnel vetting** (בדיקת
   מהימנות) for staff with access (363 §12(e)-(f)).
8. **Incident reporting flowed down.** Directive 366 §10 puts a **2-hour
   telephone reporting clock** on the bank "at any hour and on any day", and §11
   presumes a material technological failure *is* a cyber event until proven
   otherwise. An unexplained anomaly in our system starts that clock.
9. **Exit and data-return terms**: what data exists, who owns it, how it is
   returned or destroyed (359A §23(g)-(h)).

## Where Pulse stands against that list

**[C]** Already true in the product: per-user accounts, TOTP, tamper-evident
audit log, OAuth off by default behind an email allowlist, HTTPS over the
tailnet, no bank customer data.

**[C]** The known weakness, recorded in our own security follow-ups: the
application connects to Postgres as the audit table's **owner**, so a
compromised credential can disable the tamper-evidence triggers. Expect exactly
this question. There is an open Todoist task for it, deliberately deprioritised
while the data is synthetic — that reasoning does not survive a real client.

**[I]** The OAuth answer they will probe: if bank staff authenticate with
**personal Gmail accounts**, the bank loses joiner/mover/leaver control and
cannot revoke on termination. Position local password plus TOTP as the supported
path, OAuth as optional and allowlist-gated.

## The isolation badge

**[C]** The PRD puts a permanent, always-visible header badge on every screen
claiming "רשת סלולרית נפרדת (APN פרטי) — מנותק מרשת הבנק". Segmentation is
exactly the right claim: 364 §132.1.2 treats it as the primary compensating
control for third-party systems.

**[I]** But a permanently displayed security claim is an invitation to test it,
and it says nothing about the path that actually matters — bank staff opening
the dashboard **from bank-managed endpoints**. Expect: disconnected in which
direction; who operates the APN and what is that carrier's fourth-party status
(§102.2); what is physically installed on bank premises and who hardened it
(363 §12(a)); can the sensor path reach the internet; what happens when the link
drops (Directive 355 continuity); and is the isolation claim contractual with an
audit right, or a slide.

Since PR #15 the badge opens a panel showing what is isolated and what is not
(the browser session is not). See
[[icp-review-found-discarded-computation-not-narrative-dilution]].

## Escalation ladder

**[C]** Line-of-business manager plus CISO dialogue on any new third-party
initiative (§27.5-27.6) → CISO third-party due diligence (§28.10, §102.1) →
risk management as second line → senior management on test findings (§138.3) →
board only for material findings that cannot be remediated in reasonable time
(§138.4) or material outsourcing (359A §12) → Supervisor of Banks (359A §33).

For Pulse, levels 1-3 fire and levels 5-6 almost certainly do not.

## What a yes and a no look like

**[I]** A **yes** is quiet and conditional: a list of contract clauses and a
remediation timetable, not enthusiasm. A **no** is also quiet — the review simply
does not conclude, and the business sponsor is told "security hasn't cleared it
yet." This persona rarely says no out loud, which is why a demo that never
addresses them reads as success right up until it stalls.

## National layer

**[C]** The INCD published a supply-chain cyber methodology, and in 2025 a
certification mark specifically for **suppliers of banks and financial
institutions**. A bespoke national scheme for exactly this vendor category is
itself evidence that someone decided vendors like us are the soft entry point.

Related: [[icp-operations-champion-persona]], [[icp-economic-signoff-persona]], [[icp-persona-method]]
