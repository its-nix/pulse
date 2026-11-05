# PdM Knowledgebase

The team's shared memory: an [Obsidian](https://obsidian.md) vault of atomic
notes covering research (NILM/PdM literature, datasets, benchmarks,
experiments), engineering (patterns, gotchas, decisions), product/UX, and
process/ops knowledge.

## Using it

- **In Obsidian**: File → Open Vault → select this `pulse-kb/` folder. Shared config
  (link style, template) is versioned; your workspace layout stays local.
- **From a terminal / agent**: everything is plain Markdown under `notes/` —
  `grep` is the search engine. Start at `index/README.md` for a generated map.
- **With Claude Code**: the conventions are in [CLAUDE.md](CLAUDE.md) (loaded
  automatically for agents working here). Use the `kb-write` skill to record
  learnings and the `kb-curate` skill for the weekly cleanup pass.

## GitHub and Drive navigation

Start with [Drive assets and KB boundary](notes/drive-assets-and-kb-boundary.md) for verified Pulse Drive assets and the company-wide [Nix KB directory](https://github.com/its-nix/knowledgebase/blob/main/company/github-drive-directory.md). The latter is a private organization reference, not a substitute for project technical truth.

## Ground rules (short version)

One concept per note · dedup before writing · frontmatter per the schema in
[CLAUDE.md](CLAUDE.md) · link with `[[wikilinks]]` · never hand-edit `index/` ·
notes ride your task branch into `main`.
