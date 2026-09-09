---
type: resource
domain: product
tags: [icp, persona, bank-hapoalim, facilities, maintenance, buyer]
task: "6hGrHHG8JrjF3Xjx"
author: Lior-Nis
created: 2026-09-08
status: draft
sources: ["docs/research/2026-09-07-icp-operations-champion-bank-hapoalim.md", "docs/research/2026-09-07-israeli-building-maintenance-statutory-frame.md", "docs/research/2026-09-07-bank-hapoalim-org-and-approval-map.md"]
---

# ICP Operations Champion Persona

One of three buyer personas used to review Pulse product and UX decisions before
they reach a real client. Driven by the `icp-operations-champion` agent. Full
citations live in `docs/research/2026-09-07-icp-operations-champion-bank-hapoalim.md`;
this note is the distilled brief.

Lines are marked **[C]** confirmed from a primary source or **[I]** inferred.

## Who they are

**[C]** Facilities is **אגף הלוגיסטיקה** (Logistics Department), and it does
**not** sit at management-board level. It sits inside **החטיבה הפיננסית**, the
Finance/CFO division under **Ram Gev**. The bank's 2025 ESG report says
operational-environmental management is "באחריות הממונה על החטיבה הפיננסית
ובהובלה של מנהל אגף הלוגיסטיקה".

**[C]** The head of אגף הלוגיסטיקה is **not named** in any primary source. Below
them sit מחלקת הבינוי, מחלקת ביטחון ובטיחות, מהנדס הבטיחות של הבנק and יחידת
התחבורה — all evidenced by the published membership of the quarterly **ועדת
בטיחות**, which that person chairs and which Internal Audit attends.

**[C]** The bank retains its own **מפקחי האחזקה** performing annual external
inspections, i.e. an in-house supervisory layer over outsourced execution.

**[I]** So the champion is a department head reporting into Finance, not an
executive. They influence a budget they do not own. That shapes everything: they
need ammunition for someone else's approval conversation, not just a tool.

## The estate they are responsible for

**[C]** 159-160 branches. 78,201 m² of branch floor area inside a 246 thousand m²
estate (168k owned, 78k leased). The bank runs an **active branch-consolidation
programme** — the network is shrinking, not growing.

**Correction to our own materials:** our client notes describe "100+ branch
sites" as a growth-shaped rollout target. Pitching a rollout sized on a growing
network argues against the client's stated direction.

**[C]** Live capital programme: **פועלים סנטר**, roughly NIS 970m purchase plus
an NIS 80m option, plus **~NIS 420m of finishing works contracted 2024-2025**,
with the move planned during **2027** and a **LEED Gold** target "תוך שילוב
מערכות מדידה מתקדמות".

## They already have a monitoring layer

**[C]** This is the fact most likely to be missed. The bank states it operates
"מערכות שליטה ובקרה ממוחשבות, המנהלות את צריכת האנרגיה בבנק... **ומתריעות על
תקלות משמעותיות**" — computerised control systems that already alert on
significant faults. It runs an electricity BI database that "מאפשר לנו... **לאתר
נכסים שבהם מתעורר חשש לחוסר יעילות בצריכה או לתקלה**". It enforces "התממשקות
מלאה בין חדרי הבקרה המרכזיים לבין הסניפים והמבנים".

**[C]** The HVAC fleet is split units, central split, **VRF**, and water- and
air-cooled **chillers**; three new VRF systems in 2025; COOL MASTER controllers
at most sites; 13 **Wint** water systems with automatic leak alerts. Certified
**ISO 50001** (2024), ISO 14001, ISO 27001/27032.

**[I]** Consequence: "we will alert you to faults" is not a new capability to
this person. The new thing has to be **prediction with a time horizon**, and the
demo has to make that distinction obvious within seconds, or they mentally file
Pulse next to what they already own.

## Their year is a statutory calendar, not a fault queue

**[C]** The obligations that bind this estate (full citations in the statutory
frame file):

| System | Interval |
|---|---|
| High-rise public electrical installation — generator run, transfer switch, emergency lighting, earthing, LV and HV panels, transformers | **annual** |
| Generator | 5 years |
| UPS system earthing | 5 years |
| Commercial building over 500 m² — maintenance / inspection | annual / 5 years |
| **Lifts** | **6 months**, report filed within 14 days |
| Cooling towers — Legionella sampling, clean and disinfect | annual minimum |
| Cooling towers — operational / visual | daily / weekly |
| Energy survey (סקר אנרגיה) | 4.5 years, or **6 holding ISO 50001** |
| Branch accessibility audit | 5 years, chain-level |

**[C]** Four consequences that change the pitch:

1. **Liability is personal.** חוק הרשות הארצית לכבאות והצלה §79 presumes a
   corporate officer breached their duty when the corporation offends, rebuttable
   only by proving they did everything possible. פקודת הבטיחות בעבודה §194 treats
   a bank tower "כאילו היו מפעל" for lifts and pressure vessels and puts liability
   on the **owner**.
2. **A defect found starts a clock.** "ליקוי שהתגלה בזמן הבדיקה, **יתוקן בלא
   דיחוי**" (high-rise electrical §19(ד)); same in the UPS and panel regulations;
   a lift with a disqualifying defect may not operate until repaired (§60א).
3. **ISO 50001 is worth money.** Three consecutive certified years stretch the
   mandatory energy-survey cycle from 4.5 to 6 years. Hapoalim has held it since
   2024.
4. **Two regime changes land inside a contract horizon.** HVAC work on a tower's
   chiller plant needs a **דרגה 3** licence under the 2025 licensing law, phasing
   in around January 2027 — the same year as the move. And by **1 March 2028**
   office fire regulations must be reissued on an NFPA 101 basis.

**[I]** So the strongest argument to this persona is not accuracy. It is that
every alert, threshold change and acknowledgement becomes **evidence of
diligence** against obligations that carry personal officer liability — but only
if the record is tamper-evident and exportable. That is where their questions
will go, and it points straight at the same audit-log ownership weakness the
security persona will raise.

## What they have been burned by

**[C]** The PRD states as a guiding principle: "מעט התראות, נכונות, בערוץ הנכון.
**הצפת התראות שוחקת אמון**" — few alerts, correct ones, right channel; flooding
erodes trust.

**[I]** That sentence reads as written by someone who has lived through the
opposite. Treat alert discipline as this persona's first test of the product,
ahead of any prediction claim. An alert they cannot triage is worse than no
alert, because the statutory clock above means knowing is itself a liability.

**[C]** No incident specific to Hapoalim's estate was found in any primary
source. The "bad day" picture above is built from statutory consequences and the
bank's own disclosures, not from recorded events.

## What they report upward

**[C]** Three streams: **energy and environment** (the electricity BI database,
ISO 50001 and ISO 14001 management review); **safety** (quarterly ועדת בטיחות
they chair, with Internal Audit present); **business continuity** (the bank's
BCM programme runs to BoI Directives 355 and 357, with 364 arriving May 2026,
and physical infrastructure critical to operational continuity is in scope).

**[I]** A screen that produces something they can paste into one of those three
reports is worth more to them than a screen that is merely pleasant to use.

## What a yes and a no look like

**[I]** A **yes** sounds like them asking operational detail: can I mute a
sensor, who sees the acknowledgement, can I export last quarter. That is them
imagining living with it. A **no** is enthusiasm without those questions — polite
interest from someone who has already decided it is a second system beside the
one they have.

## Open gaps

**[C]** The contracting model for building and MEP maintenance is **NOT FOUND**.
The bank names only security, cleaning and canteen as contractor categories,
while its procurement spend table carries "בינוי, נדל"ן ואחזקת מבנים ונכסים".
No comparable Israeli facilities-tender SLA language was retrieved, so **no
response-time figure anywhere in our materials is sourced**.

**[I]** The PRD assumes national manager / regional manager / technician roles.
No primary source confirms that mirrors Hapoalim's actual facilities org.

Related: [[icp-security-gatekeeper-persona]], [[icp-economic-signoff-persona]], [[icp-persona-method]]
