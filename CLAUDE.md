# PdM

Predictive-maintenance smart-building system. Canonical domain terms:
`CONTEXT.md`. Architecture decisions: `docs/adr/`.

## Direction (`docs/VISION.md`)

The vision and 12-month roadmap decide what gets worked on. Before starting a
task, check it against the roadmap. If it serves no phase, or it is on the
**Not now** list, say so and get Lior's go-ahead **before** starting it.

## Knowledgebase (`pulse-kb/`)

The team's shared Obsidian vault of atomic notes — research, benchmarks,
datasets, engineering patterns, process knowledge.

- **Before** starting a research/benchmark/UX/experiment task: `grep -ril '<topic>' pulse-kb/notes/`
  for prior art, and skim `pulse-kb/index/README.md`.
- **After** any task that produced learnings worth keeping: use the **kb-write**
  skill to record them as atomic notes on your task branch.
- Full conventions and frontmatter schema: `pulse-kb/CLAUDE.md`. Never hand-edit `pulse-kb/index/`.

## Company context and business assets

The verified Nix company knowledgebase is [its-nix/knowledgebase](https://github.com/its-nix/knowledgebase/blob/main/START-HERE.md). Its [project ownership boundaries](https://github.com/its-nix/knowledgebase/blob/main/_meta/project-kb-boundary.md) and [Drive directory](https://github.com/its-nix/knowledgebase/blob/main/company/github-drive-directory.md) are the current cross-venture navigation; do not assume a local `~/Projects/nix` checkout or unpublished venture/client notes exist.

The [Pulse Drive asset bridge](pulse-kb/notes/drive-assets-and-kb-boundary.md) identifies the access-controlled business document folder. Technical/research notes remain in `pulse-kb/notes/`; product priority remains governed by `docs/VISION.md`. Cite permitted Drive assets by URL where useful, but do not mirror client records into Git or configure automatic two-way sync. Propose safely sourced transferable knowledge to the company KB through its reviewed workflow.
