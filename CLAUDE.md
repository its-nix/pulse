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

## Company context

Business context for this project — what Nix is, who the client is, what the
current bet is — lives in the company knowledgebase at `~/Projects/nix`.

- Venture note: `ventures/Pulse.md`
- Client: `clients/Bank Hapoalim.md`, `clients/Poalim Center PdM PoC.md`
- Company: `company/Nix.md`, `company/Current Bet.md`

Do not duplicate that context here, and do not write project research there —
see `~/Projects/nix/_meta/project-kb-boundary.md`.
