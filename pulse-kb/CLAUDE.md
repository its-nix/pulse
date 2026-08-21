# pulse-kb/ — the PdM team knowledgebase (agent contract)

This directory is an Obsidian vault of **atomic notes**: one concept per note,
linked with `[[wikilinks]]`. It is the shared memory of the team — research
findings, benchmark numbers, datasets, engineering patterns, gotchas,
decisions, process/ops knowledge. Four people's agents write here; this file
is the single source of truth for how.

## Layout

- `notes/` — ALL notes live here, flat. Filenames are `kebab-case.md` and match the H1.
- `attachments/` — images/CSVs referenced by notes (benchmark plots etc.).
- `index/` — **generated** MOCs. Never edit by hand; never touch in a task PR.
  Regenerated only by the weekly curation pass via `scripts/build_index.py`.
- `templates/note.md` — Obsidian template matching the schema below.

## Frontmatter schema (required on every note)

```yaml
---
type: finding | benchmark | dataset | paper | pattern | gotcha | decision | process | resource
domain: research | engineering | product | ops
tags: [nilm, hvac]            # lowercase kebab-case, freeform but greppable
task: "6hH4fJfjm392xr9x"      # Todoist task id/url this note was born from; omit if none
author: Lior-Nis              # your GitHub handle
created: 2026-08-18           # YYYY-MM-DD, date the note was first written
status: draft | evergreen | superseded
superseded_by: other-note     # only when status: superseded
sources: [https://...]        # REQUIRED for research-domain notes (papers, datasets, benchmarks)
---
```

## Note rules

1. **One concept per note.** A benchmark result per dataset×model, a single
   pattern, a single dataset profile — not a task report. If your finding has
   an "and" in it, it is probably two notes.
2. **H1 = title = filename** (title in Title Case, filename in kebab-case).
3. **Dedup before writing**: `grep -ril '<key terms>' pulse-kb/notes/` — if a note on
   the concept exists, extend/update it instead of creating a near-duplicate.
4. **Link liberally** with `[[wikilinks]]`. Dangling links are welcome — they
   mark notes worth writing, not errors.
5. **Anchor every new note**: add a `[[wikilink]]` to it from at least one
   existing related note when a natural anchor exists — a note with zero
   inbound links is invisible to graph navigation.
6. Body in English. Keep it short; put long raw data in `attachments/` and link it.
7. Notes ride the task branch and land in `main` with the task's PR.

## Skills

- `kb-write` — use when a task produced learnings worth keeping; enforces the
  decompose → dedup → write → self-check procedure.
- `kb-curate` — weekly maintenance pass (dedup across branches, schema drift,
  dangling-link report, index regeneration) producing a cleanup PR.
