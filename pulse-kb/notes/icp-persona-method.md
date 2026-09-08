---
type: process
domain: product
tags: [icp, persona, method, agents, decision-making]
task: "6hGrHHG8JrjF3Xjx"
author: Lior-Nis
created: 2026-09-08
status: draft
sources: ["docs/research/2026-09-07-icp-security-gatekeeper-bank-hapoalim.md", "docs/research/2026-09-07-icp-operations-champion-bank-hapoalim.md", "docs/research/2026-09-07-icp-economic-signoff-bank-hapoalim.md"]
---

# ICP Persona Method

How Pulse uses three buyer personas to check product and UX decisions before
they reach a real client, and the rules that keep them from becoming a
better-dressed guess.

## Why they exist

The demo-dashboard redesign task (Todoist 6hGrHHG8JrjF3Xjx) rests on a
hypothesis: that the demo tells three buyers' stories interleaved on one screen,
so every stakeholder filters out two-thirds of what they see. That hypothesis
came from a quick persona simulation run inside one conversation, against
written specs rather than the live product, using general enterprise-sales
pattern knowledge. The task description says so itself, and says to treat it as
"a second, unconfirmed hypothesis worth sanity-checking, not a diagnosed problem
to fix outright".

These personas are that same simulation done properly: grounded in primary
sources, reusable, and testable. They exist to **sanity-check the hypothesis**,
and "the hypothesis does not hold, change nothing" is a legitimate result.

## The three

| Persona | Agent | Brief |
|---|---|---|
| Security / IT gatekeeper | `icp-security-gatekeeper` | [[icp-security-gatekeeper-persona]] |
| Facilities operations champion | `icp-operations-champion` | [[icp-operations-champion-persona]] |
| Economic sign-off | `icp-economic-signoff` | [[icp-economic-signoff-persona]] |

## Three layers, deliberately separate

1. **Evidence** — `docs/research/2026-09-07-icp-*.md` plus two shared reference
   files (the org and approval map, the Israeli building-maintenance statutory
   frame). Every claim carries a primary-source URL. Nothing is written here
   that a source does not support; gaps say NOT FOUND.
2. **Brief** — the three persona notes in this vault. Distilled, human-readable,
   every line marked **[C]** confirmed or **[I]** inferred.
3. **Agent** — `.claude/agents/icp-*.md`. Thin. Identity, veto, review contract,
   and an instruction to read its brief first. Facts live in layer 2 so that
   updating a fact updates every future run.

Keeping the layers apart is the point: when a real Hapoalim conversation
confirms something, one line in layer 2 flips from [I] to [C], and the agents
inherit it without being rewritten.

## Permissions

The agents are **advisory only**: `tools: Read, Glob, Grep`. No Write, no Edit,
no Bash, no web access. They read the repo and their brief, and return an
opinion. They cannot change code, run commands, or reach the network. Anything
they recommend is applied by a human or by the main session, never by them.

## The review contract

Every persona returns the same five-part shape, so three runs are comparable
side by side and can be pasted into a note without editing:

1. **What I noticed first** — in order, before being asked anything.
2. **What I would ask** — the questions this person actually raises.
3. **What is missing for me** — what they need that is not there.
4. **What is noise to me** — what is on screen for somebody else.
5. **Verdict** — go / no-go / need-to-see-more, with one reason.

## Calibration before use

A persona that has not been tested is a guess with citations. Before any persona
walks the current demo, run it against the **original mockup situation** as the
recording memo describes it, with the bank's actual objection withheld: a
polished mockup, a static unauthenticated share link, a footer disclosing
simulated data.

Pass conditions:

- The security persona raises **deployment, hosting or access** before anything
  else. The bank's one confirmed real objection was "is this deployed
  anywhere?", so a persona that misses it is not modelling this buyer.
- The operations persona raises **alert discipline** unprompted. The PRD states
  it as a guiding principle, so it should surface without being led.
- The economic persona asks for the **shekel number and its method** before any
  feature.
- **Any persona that leads with layout, spacing or visual polish fails
  calibration** — that is precisely the wrong altitude, and the failure mode the
  redesign task warns against.

Record the calibration result here when it is run, so the next person knows the
personas were tested rather than merely written.

## Rules for using them

- **Never treat a persona verdict as a client fact.** It is a structured
  prediction from published evidence. It ranks and challenges ideas; it does not
  confirm them.
- **Confirmed beats inferred.** When an [I] line drives a product decision, say
  so in the decision record.
- **Update the brief, not the agent**, when new facts arrive.
- **Do not use unconfirmed names in a client meeting.** The only CISO name we
  have is from a 2020 press release with no later confirmation, and two
  department heads are unnamed anywhere public.

Related: [[icp-security-gatekeeper-persona]], [[icp-operations-champion-persona]], [[icp-economic-signoff-persona]], [[pdm-prd-au-2026-054]]
