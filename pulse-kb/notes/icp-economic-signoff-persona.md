---
type: resource
domain: product
tags: [icp, persona, bank-hapoalim, budget, procurement, buyer]
task: "6hGrHHG8JrjF3Xjx"
author: Lior-Nis
created: 2026-09-08
status: draft
sources: ["docs/research/2026-09-07-icp-economic-signoff-bank-hapoalim.md", "docs/research/2026-09-07-bank-hapoalim-org-and-approval-map.md"]
---

# ICP Economic Signoff Persona

One of three buyer personas used to review Pulse product and UX decisions before
they reach a real client. Driven by the `icp-economic-signoff` agent. Full
citations live in `docs/research/2026-09-07-icp-economic-signoff-bank-hapoalim.md`;
this note is the distilled brief.

Lines are marked **[C]** confirmed from a primary source or **[I]** inferred.

## Who they are

**[C]** There is **no properties, logistics, real-estate or procurement
executive on the 12-member management board**, confirmed three ways: the
published board list, the org chart in the 2025 annual report, and Regulation
26א of the Periodic Report, which is the exhaustive statutory list of senior
officers.

**[C]** The money therefore sits with the **CFO division (החטיבה הפיננסית)**
under **Ram Gev**, a deputy CEO and board member, because that is where אגף
הלוגיסטיקה reports. Procurement is a separate department, **אגף הרכש התאגידי**,
running on ERP with "הפרדת סמכויות בשלבים קריטיים בתהליך הרכש" and roughly
**2,400 suppliers** contracted in 2025.

**[C]** Neither department head is named in any primary source.

**[I]** The person in the room is unlikely to be the CFO. The confirmed pattern
elsewhere in the bank (a "Business Operations Lead" posting inside the
Technology Division) is that **budget, supplier contracts and procurement
processes are owned by a business-operations staff role reporting to the אגף
head**, not by the division head. If facilities mirrors IT, that staff role is
the commercial counterpart — and they are the one who will actually read a
business case.

## The approval path, and what is genuinely unknown

**[C]** Bank Hapoalim publishes **no capital-expenditure approval threshold, no
annual-budget approval clause, and no schedule of delegated authorities.** This
was searched exhaustively across the 2025 corporate-governance chapter, the full
Periodic Report including the governance questionnaire, and the English annual
report. **Do not assert a threshold.**

**[C]** ⚠ The **NIS 300 million** figure that circulates is **not** a purchasing
threshold. It is a *related-party materiality* criterion under §5.7 ("אמות מידה
בנוגע לעסקות בעלי עניין"), applying only to transactions in which an officer or
interested party has a personal interest. Quoting it as a capex threshold is an
error that would be visible to this persona immediately.

**[C]** What is published: the board approves the **multi-year strategic plan**;
an overall bank budget exists as a real approval instrument; and the confirmed
appointment pattern is **CEO recommends, board approves**. There is **no budget
committee**. The relevant board committees are **אסטרטגיה ופיתוח עסקי** (chaired
by Chairman Noam Hanegbi) and **טכנולוגיית מידע וחדשנות טכנולוגית** (chaired by
**Odelia Levanon since 1 March 2026**).

**[C]** Combined with the security file's finding that Directive 359A's
outsourcing carve-out likely exempts a building-sensor system from board
approval: a PoC-scale engagement probably never reaches a board committee at
all. It is a departmental spend decision routed through corporate procurement.

## What their world looks like

**[C]** The bank runs an **active branch-consolidation programme** against 159-160
branches. The estate is 246 thousand m². The live capital story is **פועלים
סנטר**: roughly NIS 970m purchase, an NIS 80m option exercised, and **~NIS 420m
of finishing works contracted in 2024-2025**, moving during **2027**, targeting
**LEED Gold** with "מערכות מדידה מתקדמות ותכנון מערכות מיזוג בעלות השפעה
אקלימית מופחתת".

**[C]** The bank holds **ISO 50001** (2024) and ISO 14001, and holding ISO 50001
for three consecutive years stretches the statutory energy-survey cycle from 4.5
to 6 years — a concrete, quantifiable regulatory saving that an energy-evidence
system helps protect.

**[I]** Two consequences. First, a shekel-savings pitch has a real place to
attach: published ESG and energy commitments plus a certification with a
measurable regulatory dividend. Second, **the timing argument is stronger than
the savings argument** — a system installed before the 2027 move gives the new
tower a measurement baseline, which is exactly what "מערכות מדידה מתקדמות" in
their own LEED Gold commitment implies they need.

## What a business case must contain for them

**[I]**, structured from what the bank publishes about how it evaluates spend:

1. **One trustworthy shekel number**, not a feature tour. The PRD already leads
   the national KPI row with "חיסכון ממומש החודש" and the insights screen leads
   with a cumulative monetary value. The product is already shaped for this
   persona; the demo path is not.
2. **Method visible behind the number.** This is the persona most likely to ask
   how "realized savings" is computed, and a savings figure they cannot
   reconstruct is worse than a smaller one they can. Our deterministic engine is
   the answer, and it is a genuine differentiator against black-box competitors.
3. **What happens after the PoC**, in procurement terms: supplier onboarding
   through אגף הרכש התאגידי, contract shape, exit terms.
4. **Attachment to an existing commitment** rather than a new initiative. ESG
   targets, ISO 50001, the 2027 move, and continuity obligations are all live
   programmes with existing budget lines.

## What a yes and a no look like

**[I]** A **yes** is procedural: they start asking who owns this internally, how
it gets onto a work plan, what procurement needs. A **no** is a compliment about
the product followed by no ownership question at all.

**[I]** Their veto is quiet and structural. They do not argue with the
technology; they decline to sponsor it, and without a sponsor there is no
approval path, because the approval path is not published and runs on internal
sponsorship.

## Open gaps

**[C]** Names of the heads of אגף הלוגיסטיקה and אגף הרכש התאגידי: **NOT FOUND**.
Any published capex approval threshold: **NOT FOUND**. How a PoC-to-contract
transition is governed at this bank specifically: **NOT FOUND**. No suppliers or
tenders portal exists — every plausible subdomain is NXDOMAIN and none appears
in the bank's sitemap, so supplier onboarding requirements could not be read
first-hand.

**[I]** Whether the intermediary consultancy (A-UNITE) is already a registered
supplier is unknown to us and materially changes the path. Worth asking them
directly — it is the cheapest unblocking question available.

Related: [[icp-security-gatekeeper-persona]], [[icp-operations-champion-persona]], [[icp-persona-method]]
