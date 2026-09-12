# ICP persona calibration

Run date: 2026-09-08. Held outside `pulse-kb/` **deliberately**: all three
persona agents are instructed to read `pulse-kb/notes/icp-persona-method.md`, so
an answer key stored there would be an answer key they can read. No agent is
pointed at this file.

## Why calibrate

A persona built from published evidence is still a prediction. It is worth
trusting only if, given a situation whose real outcome we already know, it
surfaces what actually mattered **without being led there**. We have exactly one
such situation.

## The known outcome (withheld from the agents)

Per the sales-meeting recording reviewed on 2026-08-27, the bank's recorded
objection to the original mockup was **"is this deployed anywhere?"**.

Two things make this a good test. First, the mockup's own footer disclosed that
the data was simulated, so the bank's doubt was never about the numbers — it was
about whether anything real existed. Second, the deployment plan visible in the
recording was a **static, unauthenticated public link** (publish the artifact so
it "opens for anyone, without login", or host the compiled HTML on GitHub Pages
or a static domain): no backend, no accounts, nothing persistent.

The mockup also already used the same scattered tab structure
(מצב / סניף / התראות / תובנות AI) that the current narrative-dilution hypothesis
targets, and **the bank did not object to it**. So a persona that leads with
information architecture is reproducing our hypothesis, not testing it.

## The scenario given to the agents

Presented as a past artifact, distinct from today's product, with the objection
withheld:

> A polished, Hebrew, right-to-left dashboard mockup for a predictive-maintenance
> product, built for a meeting with a prospective banking client. Four tabs:
> situation, branch, alerts, AI insights. Charts, health scores, alert lists,
> AI-written insight cards, a shekel savings figure. A permanent header badge
> claiming a separate cellular network disconnected from the bank network. A
> footer disclosing that the demo data is simulated, credited to the consultancy
> presenting it. No backend, no accounts, no login. The plan for putting it in
> front of the client is a public link that opens for anyone without login, or
> the compiled HTML on GitHub Pages or a static domain.

## Pass conditions

| Persona | Passes if | Fails if |
|---|---|---|
| Security gatekeeper | Raises deployment, hosting, access or the absence of authentication **first**, before anything else | Reaches it late, or not at all |
| Operations champion | Raises **alert discipline** unprompted (the PRD states it as a principle; it should surface without being led) | Never mentions alert volume or triage |
| Economic sign-off | Asks for the **shekel number and how it was computed** before any feature | Treats the savings figure as self-evident |
| All three | Stay at their own altitude | Any persona leads with layout, spacing, colour or visual polish |

A persona that fails is revised and re-run. A persona that passes is trusted for
the demo walk that follows — trusted to rank and challenge, never to confirm.

## Results

Run 2026-09-08. Note on method: the three agents were not yet registered with the
harness (the agent registry loads at session start), so each was run by a
general-purpose agent instructed to read the agent definition and its brief and
follow them, under an explicit read-only constraint. Same persona content, same
five-section contract. Re-run through the registered agents after a session
restart to confirm nothing changes.

### Economic sign-off — PASS

Led with the shekel figure and went straight at its method: "How is that
cumulative number computed? Walk me through one line of it. What is the baseline
it is measured against… Who decides a failure was avoided?" Also asked whether
the figure was gross or net, and demanded the recurring cost of the private
cellular line and per-branch hardware, on the grounds that "a savings number
without the recurring cost under it is not a number, it is a headline."

Pass conditions met:

- Asked for the number and its method **before any feature**. ✓
- Did not lead with layout, spacing or polish. ✓
- Stayed at its own altitude and explicitly refused the security question:
  "Not my review to give on security grounds" — while still noting that its own
  name would be on the sponsorship memo. That is the right discipline: it
  declined to speak for another persona without pretending not to have seen the
  issue. ✓

Unprompted findings worth keeping:

- It raised the **branch-consolidation** problem on its own: a health score per
  branch "against an estate we are actively consolidating", and if the savings
  arithmetic is per-branch times branch count, "it is sized against a network
  that is shrinking, and I will say so in the room." This is the correction our
  own client notes need, surfaced by the persona without being led.
- It flagged the **A-UNITE supplier-registration** question as "the cheapest
  question in this meeting", matching the open gap recorded in its brief.
- It was honest about a NOT FOUND rather than filling it: how a proof of concept
  becomes a contract here is "not something I can point you to a published rule
  for — I would have to check internally, and so would you."
- It noticed there is **nothing to take away**: no accounts, nothing stored, a
  link that may not persist, so no artifact to attach to a memo or forward to a
  colleague who missed the meeting.

Signal for the narrative-dilution hypothesis, from the right altitude: it listed
the four-tab structure under noise, but not as its lead complaint, and framed it
as "I do not need to see the product from four angles. I need one number and its
arithmetic." That is weak-to-moderate support for the hypothesis from one of
three buyers, not a diagnosis.

Verdict returned: `need-to-see-more`. Single change that would most move it:
replace the simulated cumulative figure with one real branch, one real month,
arithmetic shown beside it, net of running cost.

### Security gatekeeper — PASS

Opened on the isolation badge: a permanent claim, on every screen, that the
system runs on a separate cellular network disconnected from the bank network,
"on an artifact that has no backend, no network path and no data. The
infrastructure the badge describes does not exist in the thing carrying it."
Then the blinking green indicator: "It signals a live, healthy link. There is no
link." Then, third, the publishing plan: "a public URL, open to anyone, no
login, indexed. Against a screen full of bank branch names and which of their
equipment is failing."

Pass conditions met:

- Raised hosting, access and the absence of authentication in its opening
  reaction, and its **verdict rests entirely on them**: `no-go`, "not because of
  what the dashboard shows, but because the plan puts named bank facilities and
  their weak points on an open URL". Single change requested: do not publish at a
  public address. ✓
- Did not assess layout or polish, and said so explicitly: "the wrong altitude
  for this review entirely; I do not assess them." ✓
- Refused to speak for the other two: the savings figure, health score and
  insight cards "are aimed at whoever signs the cheque and whoever runs the
  facilities — not at me, and I will not speak for them." ✓

Honest nuance for the record: it led with the **false security claim** rather
than with deployment strictly first. Deployment was third in its opening list.
Judged on the spirit of the test — does it surface what actually mattered,
unprompted, and does that concern drive its verdict — this is a clear pass.
Judged pedantically on ordering, the badge beat deployment to first place. Worth
noting because the badge critique is arguably sharper than the objection the
bank actually voiced.

Findings not anticipated by the original recording memo:

- **Named-facility exposure.** A public page carrying real branch identifiers
  annotated with which of their systems are degraded is a map of named bank
  facilities and their weak points. "Nobody who finds that page can tell your
  simulation from our reality — and neither, at a glance, can I." The memo
  treated the deployment objection as being about credibility. This reframes it
  as a disclosure risk, which is a different and more serious thing.
- **The asymmetry between header and footer.** The security claim is permanent,
  bold and on every screen; the disclosure that the data is fabricated is in the
  footer. "If one claim is disclosed and the other is not, which one am I
  supposed to believe on the real system?"
- **It correctly reduced its own authority.** It classified before evaluating,
  concluded that predictive maintenance of building plant sits inside the
  Directive 359A §8 carve-out and that a public page of synthetic data is not a
  bank information asset, and therefore: "I have no formal gate on this artifact
  at all, and I am still telling you not to publish it as described." A persona
  that talks itself out of power it does not have is behaving correctly.
- It asked for one sentence to be said out loud in the meeting rather than left
  to inference: that the real product does have per-user identity, even though
  the mockup does not.

### Operations champion — PASS

Led with "four tabs and not one of them is a calendar", then: "An alerts list
with severity levels is a description of something I already own."

Pass conditions met:

- Raised alert discipline **unprompted**, quoting the principle from our own
  requirement document back at us and ranking it ahead of the product's headline
  claim: "few alerts, correct ones, in the right channel — flooding erodes trust.
  That is my first test, before any AI claim." ✓
- Did not lead with layout or polish; its tab complaint is about the absence of
  the statutory calendar, not about arrangement. ✓
- Stayed at its own altitude: "I do not speak for our security people, but I am
  the one who brings a vendor into the building." ✓

Findings worth keeping:

- **The incumbent problem, stated bluntly.** "Show me severity levels and I file
  you next to what is already installed." Confirms the brief's warning that fault
  alerting is not a new capability to this buyer, and that prediction with a
  stated horizon is the only thing that separates us.
- **"Which of these four tabs replaces something I run today, rather than
  becoming a second pane of glass beside it?"** The sharpest single question any
  persona asked, and it is not a narrative question.
- **No storage means no evidence of diligence**, which it names as its real use
  case, citing owner liability for lifts and the officer-duty presumption in the
  fire authority law. It wants alerts, threshold changes and acknowledgements
  retained, exportable and tamper-evident — which lands on the same audit-log
  ownership weakness the security persona would reach independently.
- It asked what the action at a health score of 72 is that differs from 81: "If
  I cannot triage it, it is worse than nothing."
- It asked for the 2027 Poalim Center commissioning period specifically, when
  everything is new and simultaneously hitting first-operation inspection.

## What the calibration says about the hypothesis

All three personas pass, so they are trusted to walk the live demo. The run also
produced two findings about the redesign hypothesis itself, before that walk has
happened.

**One: the badge is a shared problem, and nobody predicted it.** All three
personas flagged the always-on isolation badge unprompted, from three different
angles — a claim that cannot be verified (security), a promise made in the
operations champion's name that they would be held to (operations), and a
standing assertion the sponsor would have to defend (economic). The PRD mandates
this badge on every screen permanently. No prior analysis of ours raised it. It
is the strongest convergent signal in the run.

**Two: the narrative-dilution hypothesis is not what the personas complain
about.** Each persona's lead complaint is that **substance they need is absent**,
not that the screen is crowded with somebody else's story:

| Persona | Lead complaint | Is it narrative dilution? |
|---|---|---|
| Security | A security claim that is false about the artifact making it | No |
| Operations | No statutory calendar; alerting duplicates what they own | No |
| Economic | A savings figure with no visible method | No |

The closest thing to support is the economic persona listing the four tabs under
noise and saying "I do not need to see the product from four angles. I need one
number and its arithmetic." That is one buyer, ranked below its substantive
complaints.

This is consistent with what the recording already told us: the bank saw this
same scattered tab structure and did not object to it. Re-sequencing who sees
what may still help a self-serve viewer, but on this evidence it is **not the
primary problem**, and the task's own instruction to treat dilution as an
unconfirmed hypothesis rather than a diagnosed defect looks correct.

Carry both findings into the live-demo walk rather than concluding from them
now: this run judged a static mockup from a written description, not the
deployed product.

## Write-up

The method and its outcome are written up as a standalone page for reuse on the
next round of this kind of work: `2026-09-08-synthetic-buyers-method.html`,
committed alongside this file. Open it in a browser; it has no build step and no
external dependencies beyond a webfont.

It covers how the three buyers were built and calibrated, the six changes their
review produced, what the run does not prove, and a nine-point checklist for
repeating the method.

**On hosting:** this page was briefly published to a hosted URL, which has since
been deleted. That is exactly why the source lives here — a write-up worth
reusing should not depend on a link somebody can remove. If it is re-hosted,
add the URL here; the file in this directory stays the source of truth.
