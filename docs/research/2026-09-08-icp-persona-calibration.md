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

_Recorded below after the run._
