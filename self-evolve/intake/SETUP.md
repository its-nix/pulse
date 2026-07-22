# Phase B — Hebrew intake setup (Claude Project + GitHub connector)

Goal: your uncle chats in Hebrew to a Claude.ai Project, and each clear request
becomes a correctly-formatted `auto` GitHub issue that the Phase A loop
implements. This guide is the part only you can do (it's in your Claude.ai
account); it ends with a **capability test** that tells us whether we're done or
whether I need to build a small bridge.

## Step 1 — Create the Project
1. In the Claude.ai app (web), create a new **Project**, name it e.g.
   **"בקשות שינוי — מבנה חכם"**.
2. Open the Project's **Custom Instructions** and paste the full instruction
   block from `claude-project-instructions.md` (the fenced `text` block).

## Step 2 — Connect GitHub
1. In Claude.ai **Settings → Connectors** (or the Project's tools/connectors
   panel), add/enable the **GitHub** connector and authorize it.
2. Grant it access to the **`Lior-Nis/pdm`** repository. It needs **Issues:
   read and write** (create + comment) and repo read. It does NOT need code
   write — the loop does implementation.

## Step 3 — Capability test (this is the decision point)
In the Project chat, send this (Hebrew is fine, but be explicit for the test):

> "בדיקה: פתח בבקשה issue חדש ב-Lior-Nis/pdm עם הכותרת
> `Intake capability test` והתווית `auto`, וכתוב בגוף 'test — please close'."

Then check <https://github.com/Lior-Nis/pdm/issues>:

- ✅ **A new issue appeared, labelled `auto`** → the connector can create issues.
  **We're done** — the intake works. Delete/close that test issue, tell me it
  worked, and your uncle can start using the Project. (Add the `hold` label to
  any of his issues you want to review before the loop builds them.)
- ❌ **No issue was created / Claude says it can only read** → the connector is
  read-only. Tell me, and I'll build a tiny hosted `create_issue` bridge (an MCP
  connector on your VPS) that the Project calls instead; the Project instructions
  stay exactly the same. (See "Fallback" below.)

## Step 4 — Try a real request
Once the test passes, have your uncle (or you, as him) send a real Hebrew
request, e.g.:
> "אני רוצה שכפתור ההתראות בפינה יראה גם כמה התראות קריטיות יש, לא רק המספר הכולל."

Confirm Claude replies in Hebrew with an issue number, and that the issue on
GitHub has an English title, a `## What / ## Why / ## Acceptance criteria` body,
the Hebrew original quoted at the bottom, and the `auto` label.

## Safety reminders (already enforced by the Phase A loop)
- The loop only builds issues labelled `auto`; add `hold` to pause one.
- Auth / login / security / deploy / migration changes are denylisted — the loop
  flags them for a human instead of shipping. The Project instructions warn your
  uncle about this too.
- The loop deploys only through tests + denylist + smoke + auto-rollback; it
  never ships a red build. Watch activity via issue comments and Telegram.

## Fallback (only if Step 3 fails) — the `create_issue` bridge
If the connector can't create issues, I'll build a small MCP server exposing a
single `create_issue(title, body, labels)` tool, backed by the GitHub API with a
fine-scoped token, hosted on your VPS behind Caddy (HTTPS) and added to the
Project as a custom connector. It's a contained, testable piece — I'll only build
it if the capability test shows it's needed, to avoid standing up infra we don't
have to.
