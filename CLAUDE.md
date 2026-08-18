# PdM

Predictive-maintenance smart-building system. Canonical domain terms:
`CONTEXT.md`. Architecture decisions: `docs/adr/`.

## Knowledgebase (`kb/`)

The team's shared Obsidian vault of atomic notes — research, benchmarks,
datasets, engineering patterns, process knowledge.

- **Before** starting a research/benchmark/UX/experiment task: `grep -ril '<topic>' kb/notes/`
  for prior art, and skim `kb/index/README.md`.
- **After** any task that produced learnings worth keeping: use the **kb-write**
  skill to record them as atomic notes on your task branch.
- Full conventions and frontmatter schema: `kb/CLAUDE.md`. Never hand-edit `kb/index/`.
