---
name: kb-curate
description: Use for the weekly (or on-demand) maintenance pass of the team knowledgebase in pulse-kb/ — when asked to curate, clean up, dedupe, or audit the KB, when duplicate or drifted notes are noticed after merges, or when pulse-kb/index/ is stale.
---

# kb-curate — weekly KB maintenance pass

The schema and note rules live in `pulse-kb/CLAUDE.md`; read it first. This pass
produces one small, human-reviewed cleanup PR.

## Procedure

1. **Start from fresh `main`**: `git checkout main && git pull`, then branch
   `kb-curation-YYYY-MM-DD` (today's date).
2. **Duplicates** (concurrent task branches create them): scan `pulse-kb/notes/` for
   near-duplicate concepts. Fold any unique facts into the richer survivor,
   then mark the loser `status: superseded` with `superseded_by: <survivor>`
   and replace its body with a pointer stub. Preserve the loser's `author` and
   `task` frontmatter — supersede, don't delete; deletion is a human call.
3. **Schema drift**: validate every note against the schema in `pulse-kb/CLAUDE.md`
   (enum values, tag format, required keys, kebab-case filename = H1,
   `sources` on research notes). Fix in place. **Never fabricate metadata you
   can't recover** (e.g. a missing `author` with no git history) — flag it in
   the PR description instead.
4. **Orphans and dangling links**: find notes with zero inbound `[[wikilinks]]`
   and anchor each from a natural related note; if no natural anchor exists,
   leave it and list it in the PR description. List dangling links that look
   like typos (near-miss of an existing filename); leave intentional ones.
5. **Stale drafts**: notes `status: draft` older than ~1 month — promote to
   `evergreen` if confirmed by use, update if outdated, otherwise list in the
   PR description for their author.
6. **Regenerate the index**: `python3 pulse-kb/scripts/build_index.py` — the only
   permitted way to touch `pulse-kb/index/`. Run it last, after all note changes.
7. **Open the PR**: commit, push, `gh pr create` with a report as the body —
   duplicates resolved, schema fixes, orphan/dangling report, flagged items
   needing human input. Small PR, human merges it.

## Quick reference

| Found | Action |
|---|---|
| Near-duplicate note | Fold facts into survivor, supersede the loser |
| Invalid enum / tag format | Fix to the closest valid value |
| Missing unrecoverable metadata | Flag in PR body; don't invent it |
| Orphan with no natural anchor | Leave it; list in PR body |
| Anything ambiguous or destructive | Flag for humans; this pass never deletes notes |
