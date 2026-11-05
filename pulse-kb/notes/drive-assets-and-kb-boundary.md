---
type: resource
domain: ops
tags: [drive, knowledgebase, assets, documentation]
author: Lior-Nis
created: 2026-11-05
status: evergreen
sources:
  - https://github.com/its-nix/knowledgebase/blob/main/START-HERE.md
  - https://drive.google.com/drive/folders/1J5fnsbiOKQbxQONzcvzz_2rmQEY6lc08
---
# Drive assets and KB boundary

This is a **navigation pointer**, not a duplicated knowledge store or a sync daemon. Links and folder state checked on 2026-11-05.

| Concern | Canonical location |
| --- | --- |
| Product objectives and roadmap | [Pulse vision](../../docs/VISION.md) |
| Engineering, research, experiment findings and decisions | [Pulse KB](../README.md) (atomic notes under `notes/`; `index/` is generated) |
| Shared Nix policy and transferable learnings | [Nix company KB](https://github.com/its-nix/knowledgebase/blob/main/START-HERE.md) and [Drive directory](https://github.com/its-nix/knowledgebase/blob/main/company/github-drive-directory.md) |
| Business assets, proposals, media and signed commercial documents | [Nix/Ventures/Pulse on Drive](https://drive.google.com/drive/folders/1J5fnsbiOKQbxQONzcvzz_2rmQEY6lc08) |

The Pulse Drive folder was empty when inspected. Do not invent files, copy technical notes to Drive or assume that an unverified client agreement is signed.

## How to hand off an asset

1. Store the original business asset in the access-controlled Pulse Drive folder and retain its Google file ID.
2. Write the finding, owner, effective context and limits as a **separate** properly sourced Pulse KB note (follow [CLAUDE.md](../CLAUDE.md)). Link the relevant Drive asset only when the intended readers have access.
3. Propose cross-venture lessons to [Nix KB](https://github.com/its-nix/knowledgebase) through its evidence/review process; link the Pulse note rather than mirroring the full technical source.
4. When a Drive asset changes location, update its link in the owning note after verification. Do not use automatic two-way Markdown/Drive syncing.

Keep client names, contracts with private terms, credentials, private sensor data and unapproved financial details out of broad/public notes. A link does not grant permission or bypass the project vision and agent approval rules.
