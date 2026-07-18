# Self-Evolving PdM — Hebrew Product Requests → Autonomous Implement/Deploy Loop Design

**Status:** design approved in conversation (2026-07-18). Builds on the live PdM app (repo `pdm_v0.1`, deployed tailnet-only on the Hostinger VPS) and the subagent-driven development pipeline used throughout the project.

**Why:** the product owner wants a non-technical person (his uncle) to request changes by talking to Claude **in Hebrew**, have those become GitHub issues, and have a background loop implement, test, and ship them to the live app — a self-evolving app driven by product-mindset input, no engineer in the loop.

**Owner decisions (locked):** intake = the Claude.ai app + a GitHub connection; autonomy = **fully autonomous to production** but **gated** (a change only ships through green tests + Codex review + a post-deploy smoke, with **auto-rollback** on smoke failure — "autonomous" never means "ship a red build"); loop runtime = a **persistent daemon on the VPS**; target = **this PdM repo + live VPS**.

---

## 1. Architecture (four stages)

```
Uncle (Hebrew, Claude.ai app)
      │  chats about a desired change
      ▼
[1] INTAKE  — Claude Project + GitHub connector: translate HE→EN, structure, file a GitHub issue labelled `auto`
      ▼
[2] LOOP    — persistent daemon on the VPS: poll oldest open `auto` issue → run one headless Claude Code implementation
      ▼
[3] IMPLEMENT (headless Claude Code, isolated git worktree) — subagent pipeline + Codex review + full gates
      ▼
[4] SHIP    — on all-green: deploy to live VPS → post-deploy smoke → AUTO-ROLLBACK on failure → comment + close issue
```

The implementation engine is **Claude Code run headless** (`claude -p`, the same CLI/skills used interactively this whole project). The loop is a thin orchestrator; Claude Code does the coding, reviewing, testing, deploying, and rollback — exactly the flow used to ship every change this session.

---

## 2. Stage 1 — Intake (Claude Project + GitHub)

- A shared **Claude Project** ("בקשות שינוי — PdM") connected to the `pdm` GitHub repo via the Claude.ai GitHub connector. The uncle opens the project (web or mobile) and chats in Hebrew.
- **Project instructions (system prompt)** encode the behaviour: *"The user describes desired product changes in Hebrew. If a request is vague, ask ONE clarifying question in Hebrew. Once clear, create a GitHub issue in the pdm repo with: an English title, an English body (What / Why / Acceptance criteria), the original Hebrew verbatim quoted at the bottom, and the label `auto`. Confirm to the user in Hebrew that the request was filed (with the issue number)."*
- **Connector-capability check (do first):** the Claude.ai GitHub connector must support issue **creation**, not just read. **Fallback if it can't:** a tiny self-hosted MCP server (or a thin webhook endpoint on the VPS) exposing a single `create_issue(title, body, labels)` tool backed by the GitHub API + a fine-scoped token; the Project uses that instead. The design does not assume creation works until verified.
- **Labels as the contract:** `auto` = the loop should build it; `hold` = filed but do NOT auto-build (human wants to look first); `blocked`, `shipped`, `failed` are set by the loop.

---

## 3. Stage 2 — The loop daemon (`self-evolve`, on the VPS)

A long-running service (`systemd` unit or a supervised container) that runs a single-issue-at-a-time work loop:

1. **Kill-switch / pause check:** if a `PAUSE` file / env flag is set, sleep and re-check. (A one-command global stop.)
2. **Budget / rate check:** if the rolling API-spend cap or issues/hour cap is hit, back off. (Configurable; bounds cost and deploy frequency.)
3. **Pick work:** `gh issue list --label auto --state open` → oldest not-labelled-`hold`/`blocked`. If none, sleep and poll.
4. **Claim:** comment "🤖 picked up — implementing" and add a `building` label (so a restart doesn't double-pick).
5. **Implement (one headless Claude Code run):** spawn `claude -p "<per-issue harness prompt>"` (§4) in a fresh **git worktree** off `main`, with a bounded permission mode + the guardrail system prompt. Capture its structured result (shipped / gate-failed / needs-clarification).
6. **Handle result:**
   - **shipped:** the run already deployed + smoke-passed; comment the summary + commit/deploy details, close the issue, label `shipped`.
   - **gate-failed / rolled-back:** comment the failure (which gate, the error), label `failed`, leave open for a human. Nothing is live.
   - **needs-clarification:** comment the question (in Hebrew for the uncle), label `blocked`, move on.
7. **Cleanup:** remove the worktree; loop.

One issue at a time (no concurrency) to bound VPS resource use and avoid overlapping deploys.

---

## 4. Stage 3 — Per-issue implementation (headless Claude Code harness)

The loop invokes Claude Code headless with a **harness prompt + system prompt** that encodes the exact pipeline proven this project:

- **Understand + plan** the issue; if genuinely ambiguous, return `needs-clarification` (a Hebrew question) rather than guess.
- **Isolate:** work in the worktree on a branch `auto/issue-<n>`.
- **Implement** via `superpowers:subagent-driven-development` — sonnet implementers, **Codex adversarial review on RISKY/auth/mutating tasks** (the `option-b` policy already in this repo's memory), fable whole-plan review, conventional commits.
- **Gate (all must pass):** backend `uv run pytest -q` + `ruff` + `mypy`; frontend `npm run test -- --run` + `tsc -b` + `lint` + `build`. A red gate → **stop, return `gate-failed`, ship nothing.**
- **Ship (only if all green):** merge to `main`, deploy to the VPS from repo ROOT (the established flow: `git archive HEAD | ssh vps 'tar -x'` with the **delete-stale-source** step from memory, `npm run build`, `docker compose build/up --force-recreate backend`, `alembic upgrade head` if a migration exists).
- **Smoke:** post-deploy checks — app HTTP 200, key endpoints respond, local login returns a clean 401 (regression), no backend boot errors.
- **AUTO-ROLLBACK:** if the smoke fails, revert `main` to the pre-deploy commit and redeploy that, then return `rolled-back` with the failure. So a bad change is live for seconds, not indefinitely.
- **Report:** return a structured summary (commit(s), deploy status, smoke result) for the loop to post on the issue.

Reuses everything already in the repo: the subagent-driven-development skill, the Codex-review relay pattern, the VPS deploy playbook (incl. the `rm -rf frontend/src`-before-extract fix and the fresh-approval nuance — though here the loop is the approver), and the pdm memories (TOCTOU pattern, enumeration timing oracle, etc.).

---

## 5. Safety model (the crux of "autonomous to production")

- **Gates before ship (non-negotiable):** tests + Codex review + build all green, or nothing deploys.
- **Post-deploy smoke + auto-rollback:** crashes / broken endpoints / login regressions trigger an automatic revert-and-redeploy to the last-known-good commit.
- **Scope denylist:** the harness must NOT modify `deploy/.env`, secrets, CI credentials, the auth core (`app/services/auth.py`, `app/api/oauth.py`, session/security) or the deploy scripts **without stopping and flagging for a human** (label `blocked`, comment) — auth/infra changes are too dangerous to auto-ship. Never run destructive ops (`down -v`, `rm -rf` outside a worktree, DB drops).
- **Budget + rate caps:** a rolling API-spend ceiling and a max-deploys/hour; exceeding either pauses the loop. Bounds cost and blast radius.
- **Kill switch:** a `PAUSE` flag stops the loop between issues immediately; `hold` on an issue excludes it.
- **Isolation:** each issue is built in its own git worktree; `main` only advances on all-green.
- **Observability + notify:** every pick/ship/rollback/failure is (a) commented on the issue and (b) pushed to Telegram (`hermes`, chat 6926015052) so the owner sees prod deploys and rollbacks in real time even without watching.
- **Residual risk (stated honestly):** gates + smoke catch crashes and test failures, NOT "passes tests but is a bad UX / looks wrong." A visually-wrong-but-not-crashing change can reach the live demo until a human notices. Gates make this rare, not impossible. The Telegram deploy pings + easy `git revert` are the human backstop.

---

## 6. Runtime, auth, cost, resources

- **Where:** a `self-evolve` service on the VPS (systemd unit under a dedicated user, or a sidecar container). It has: the repo, `gh` (GitHub CLI) authed with a fine-scoped token, `git`, Docker (for tests/build/deploy), and **Claude Code installed + authenticated with an Anthropic API key** (real Claude — the implementation loop needs real coding capability, NOT the cheap OpenCode-narration path).
- **Cost:** autonomous Claude Code implementing issues is real API spend; the budget cap bounds it, but expect meaningful usage proportional to issue volume/complexity. (Owner accepted this.)
- **Resources:** the VPS is 2-core / 8 GB, already running the live demo (DB ~2.3 GB, ~4.7 GB free). One-issue-at-a-time + worktrees keep it feasible, but the loop's test/build bursts contend with the demo. Mitigations: nice/ionice the loop, cap concurrency at 1, and consider moving heavy test/build to a scheduled low-traffic window or a second small box if it strains. (A follow-up if contention shows.)
- **Secrets:** the GitHub token, Anthropic key, and any Codex/opencode keys live in the service's env (mode 600), never in git.

---

## 7. Phased delivery (de-risk; each phase is independently useful)

- **Phase A — the ship loop (core value, highest risk):** the daemon + per-issue headless Claude Code harness + gates + deploy + smoke + **auto-rollback** + issue comments + Telegram + kill switch, driven by **manually-created English `auto` issues**. Proves the autonomous implement-and-ship loop safely before wiring the intake. Scope denylist + budget/rate caps included.
- **Phase B — the Hebrew intake:** the Claude Project + GitHub connector (or the fallback MCP `create_issue` bridge if the connector can't create), with the HE→EN issue-authoring instructions. Now the uncle's chat files the issues Phase A consumes.
- **Phase C — hardening / 24-7:** budget tuning, richer smoke, self-diagnosis on repeated failures, an optional dashboard of the loop's activity (issues in-flight, ship history), and resource-contention mitigations.

Suggested order: **A first** (the risky, valuable engine — validate it with hand-written issues and watch it ship safely), then **B** (open the Hebrew front door), then **C**.

---

## 8. Constraints (bind the plan)

- Reuse the existing pipeline verbatim (subagent-driven-development, Codex-on-risky, fable whole-plan review, full gates, the VPS deploy playbook incl. the delete-stale-source and migration steps). No new review philosophy.
- The loop is itself risky infra → its own code (daemon, harness, deploy/smoke/rollback scripts, denylist) gets a Codex review + tests before it goes live.
- Auto-ship is gated + smoke-tested + auto-rolled-back; auth/infra/secret changes are denylisted to human review; a kill switch + budget/rate caps + Telegram notifications are mandatory, not optional.
- No regression to the live PdM demo — the loop must never leave the site broken (auto-rollback guarantees this for crashes; the denylist protects auth/infra).
