---
type: process
domain: ops
tags: [kb, workflow, team]
author: Lior-Nis
created: 2026-08-18
status: evergreen
sources: []
---

# KB Contribution Workflow

How knowledge flows into this vault:

1. While executing a backlog task, your Claude Code collects learnings.
2. At task completion the **kb-write** skill decomposes them into atomic notes
   (one concept each), grep-dedups against `pulse-kb/notes/`, writes schema-valid
   notes, and self-checks them. It never touches `pulse-kb/index/`.
3. Notes are committed **on the task branch** and reach `main` with the task's PR.
4. Weekly, someone runs the **kb-curate** skill: merges duplicate notes born on
   concurrent branches, fixes schema drift, reports dangling links, regenerates
   `pulse-kb/index/`, and opens a small cleanup PR for human review.

The full schema and note rules are in `pulse-kb/CLAUDE.md` — that file is the
contract; this note is just the process map.

Related: [[pdm-prd-au-2026-054]]
