---
type: process
domain: ops
tags: [todoist, prioritization, team, process]
author: Lior-Nis
created: 2026-08-20
status: draft
sources: []
---

# Grilling Shared Task Board Before Prioritizing

Before setting priorities (or writing descriptions) across a multi-collaborator
Todoist project, don't just look at the tasks assigned to the person asking —
list the *whole* project first. A per-assignee filter can hide real overlap:
in this project, two tasks freshly created (unassigned) duplicated scope
against two tasks a teammate already owned, and would have shipped as
redundant work if the full board hadn't been checked first.

Sequence that held up well as a process, roughly in dependency order:

1. **List the whole project, unfiltered by assignee**, before proposing any
   priority or new task. Check for cross-assignee overlap explicitly.
2. **Resolve overlap first** (merge/delete/link) — priority and descriptions
   on a board that still has duplicate work in it are priority on the wrong
   set of tasks.
3. **Ask what "priority" is even supposed to mean** before assigning it —
   "within my own tasks" and "across the whole team's roadmap" are different
   asks with different authority requirements (the latter needs the asker to
   actually be positioned to make that call, e.g. team lead).
4. **Ask about business drivers before ranking across workstreams** — an
   apparently research-y workstream and an apparently ship-focused one aren't
   comparable without knowing the real deadlines/motivations behind each; in
   this case the answer reframed the whole board into two explicit tracks
   with different urgency models (one deadline-driven-but-unstated, one a
   longer-horizon strategic bet run in parallel because of spare team
   capacity).
5. **Ground new task proposals in actual evidence** (git status, security
   docs, existing specs) instead of inventing plausible-sounding busywork.
   Concretely: `git status`/`git log` surfaced real uncommitted WIP, and
   grepping `SECURITY.md` for "not yet implemented" surfaced two genuine,
   already-documented follow-up items — both became real proposed tasks
   instead of guessed ones.
6. **Confirm collaborators without tasks are intentionally out of scope**
   rather than assuming — don't invent work for people whose availability/role
   isn't known.

Related: [[nilm-mcsa-fault-detection-strategy]]
