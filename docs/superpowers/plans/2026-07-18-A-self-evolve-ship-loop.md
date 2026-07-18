# Self-Evolving PdM — Phase A: The Autonomous Ship Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A persistent daemon that, for each open GitHub issue labelled `auto`, has headless Claude Code implement it via the existing subagent+Codex pipeline in an isolated worktree, then — deterministically, in Python — enforces a denylist, deploys the merge to the live VPS, smoke-tests it, and **auto-rolls-back on failure**, commenting the outcome on the issue. Driven by hand-written English issues (the Hebrew intake is Phase B).

**Architecture:** Split responsibility so the irreversible step is deterministic. **Claude Code (the "harness")** only IMPLEMENTS + GATES (tests/review/build) + COMMITS to a branch and returns a structured result — it never deploys. The **Python daemon** does the deterministic ship: a hard **denylist diff-check** → merge → deploy (the established VPS playbook) → post-deploy **smoke** → **auto-rollback** to the last-good commit on smoke failure. Kill switch, budget/rate caps, and Telegram notifications wrap the loop.

**Tech Stack:** Python **stdlib only** (subprocess orchestration — no new runtime deps); shells out to `git`, `gh` (GitHub CLI), `claude` (Claude Code CLI, headless), `docker`/`ssh`/`curl` (deploy+smoke), `hermes` (Telegram). Its own `self-evolve/` package + `uv`-run pytest. Reuses the repo's subagent-driven-development skill, Codex-review policy, and the VPS deploy playbook.

## Global Constraints

- **Spec:** docs/superpowers/specs/2026-07-18-self-evolving-app-loop-design.md (Phase A section binds).
- **The LLM never deploys.** Claude Code implements+gates+commits to a branch and returns a structured result; ALL ship steps (denylist gate, merge, deploy, smoke, rollback) are deterministic Python. Never trust the LLM to self-police the denylist or to touch prod.
- **Gates before ship (non-negotiable):** the harness must have run + passed backend `uv run pytest -q`+`ruff`+`mypy` and frontend `npm run test -- --run`+`tsc -b`+`lint`+`build`, AND the subagent-driven Codex review on any RISKY/auth task, before returning `implemented`. A red gate → return `gate-failed`, daemon ships nothing.
- **Hard denylist (deterministic, not LLM-trusted):** after implementation, `git diff --name-only main..branch`; if ANY changed path matches the denylist → **abort ship, label `blocked`, comment, do NOT deploy**. Denylist ≥ `deploy/.env`, `**/*secret*`, `deploy/**`, `.github/**`, `backend/app/services/auth.py`, `backend/app/api/oauth.py`, `backend/app/api/signup.py`, `backend/app/api/password_reset.py`, `backend/app/core/security.py`, `backend/app/models/user.py`, `**/self-evolve/**` (the loop must not edit itself), and any `migrations/versions/*` unless explicitly allowlisted (a schema change auto-shipping is high-risk — flag for human).
- **Auto-rollback:** after deploy, run the smoke; on smoke failure revert `main` to the pre-deploy commit and redeploy that, label `failed`, notify. A bad change is live for seconds, never indefinitely.
- **Kill switch + caps:** a `PAUSE` file halts the loop between issues; a `hold`/`blocked` label excludes an issue; a max-deploys/hour cap and a coarse budget guard pause the loop when exceeded.
- **Notify everything:** every pick/ship/rollback/failure → an issue comment AND a `hermes` Telegram message (chat 6926015052).
- **One issue at a time** (no concurrency) to bound VPS resource use and avoid overlapping deploys.
- **This loop is risky infra → RISKY tasks (T3 ship, T4 harness, T5 daemon) get a Codex review**; full gates every commit; the loop's own code is deployed to the VPS as a `systemd` service only after T6's dry-run passes.
- **Deploy playbook reuse (verbatim, from memory `vps-deploy-access`):** ship HEAD from repo ROOT via `git archive HEAD | ssh vps 'tar -x -C /root/pdm'`; **`rm -rf /root/pdm/frontend/src` + re-extract when the range deleted files** (git archive never deletes); `npm run build` in place; `docker compose build backend && up -d --force-recreate --no-deps backend`; `alembic upgrade head` (in the rebuilt container) only if the range added a migration; smoke checks incl. local login clean-401 regression.

---

### Task 1: `self-evolve/` scaffold + config + denylist matcher

**Files:**
- Create: `self-evolve/pyproject.toml` (stdlib runtime, `pytest` dev dep), `self-evolve/selfevolve/__init__.py`, `self-evolve/selfevolve/config.py`, `self-evolve/selfevolve/denylist.py`
- Test: `self-evolve/tests/test_config.py`, `self-evolve/tests/test_denylist.py`

**Interfaces — Produces:**
- `config.py`: a frozen `Config` dataclass loaded from env with defaults — `repo_root: Path`, `vps_host: str = "vps"`, `poll_seconds: int = 60`, `max_deploys_per_hour: int = 4`, `labels` (`auto`/`hold`/`blocked`/`building`/`shipped`/`failed`), `pause_file: Path` (`self-evolve/PAUSE`), `deploy_count_file: Path`, `denylist: tuple[str, ...]` (the glob patterns from Global Constraints), `telegram_chat: str`. `def load_config() -> Config`.
- `denylist.py`: `def matches_denylist(path: str, patterns: Sequence[str]) -> bool` (fnmatch-style, `**` = any depth); `def denylist_violations(changed_paths: Iterable[str], patterns: Sequence[str]) -> list[str]` (the subset that matched).

**Tests:** each denylist pattern matches the intended files (`deploy/.env`, a `foo_secret.json`, `backend/app/services/auth.py`, a `migrations/versions/xxx.py`, `self-evolve/selfevolve/daemon.py`) and does NOT match ordinary app files (`frontend/src/energy/EnergyPage.tsx`, `backend/app/api/energy.py`); `denylist_violations` returns exactly the offending paths; config loads defaults + env overrides.

### Task 2: GitHub issue client (`gh` wrapper) + selection

**Files:**
- Create: `self-evolve/selfevolve/github.py`
- Test: `self-evolve/tests/test_github.py`

**Interfaces:**
- Consumes: `Config`.
- Produces: `@dataclass Issue{number:int, title:str, body:str, labels:list[str], created_at:str}`; `def list_open_auto_issues(cfg) -> list[Issue]` (`gh issue list --label auto --state open --json ...` via subprocess, parse JSON); `def select_next(issues) -> Issue | None` (oldest `created_at` whose labels exclude `hold`/`blocked`/`building`); `def comment(cfg, n, body)`, `add_label(cfg,n,l)`, `remove_label(cfg,n,l)`, `close(cfg,n)` (all `gh` subprocess). All subprocess calls go through one `_run_gh(args) -> str` helper (so tests patch one seam).

**Tests (patch `_run_gh` / subprocess):** `list_open_auto_issues` parses `gh`'s JSON into `Issue`s; `select_next` picks the oldest and skips `hold`/`blocked`/`building`; returns None on empty; `comment`/`add_label`/`close` invoke `gh` with the right args.

### Task 3: Ship primitives — deploy + smoke + rollback (RISKY — Codex)

**Files:**
- Create: `self-evolve/selfevolve/ship.py`
- Test: `self-evolve/tests/test_ship.py`

**Interfaces:**
- Consumes: `Config`.
- Produces:
  - `def deployed_commit(cfg) -> str` — the git sha currently on the VPS (`ssh vps 'cat /root/pdm/.deployed_sha'` written by deploy; or derive). 
  - `def deploy(cfg, sha: str, *, migrated: bool, deleted_files: bool) -> None` — the established playbook: `git archive <sha> | ssh vps 'tar -x -C /root/pdm'`; if `deleted_files` → `ssh vps 'rm -rf /root/pdm/frontend/src'` then re-extract `frontend/src`; `ssh vps 'cd /root/pdm/frontend && npm run build'`; `ssh vps '... docker compose build backend && up -d --force-recreate --no-deps backend'`; if `migrated` → `alembic upgrade head` in the container; write `sha` to `/root/pdm/.deployed_sha`. Raises `DeployError` on any step failure.
  - `@dataclass SmokeResult{ok:bool, checks:dict[str,str]}`; `def smoke(cfg) -> SmokeResult` — app HTTPS 200, `GET /api/auth/signup/enabled` 200, local login (seeded user + wrong pw) → clean `401 bad_credentials` (NOT 500), no `ERROR`/`Traceback` in the last N backend log lines. Each check recorded; `ok` = all pass.
  - `def rollback(cfg, to_sha: str) -> None` — redeploy `to_sha` (calls `deploy`), used when smoke fails.
  - Helpers: `def range_deleted_files(base, head) -> bool` and `def range_has_migration(base, head) -> bool` (via `git diff --diff-filter=D --name-only` / `git diff --name-only` grep `migrations/versions`) so `deploy` gets `deleted_files`/`migrated` right.

**Tests (patch a single `_ssh`/`_sh` subprocess seam):** `deploy` issues the archive→build→recreate sequence in order, adds the `rm -rf frontend/src` step iff `deleted_files`, runs `alembic upgrade head` iff `migrated`; `smoke` returns `ok=False` when the login check returns 500 or a check is non-200, `ok=True` when all pass (feed mocked curl outputs); `rollback` redeploys the given sha; `range_has_migration`/`range_deleted_files` detect correctly on a crafted diff.

### Task 4: The harness — headless Claude Code per issue (RISKY — Codex)

**Files:**
- Create: `self-evolve/selfevolve/harness.py`, `self-evolve/selfevolve/prompts.py`
- Test: `self-evolve/tests/test_harness.py`

**Interfaces:**
- Consumes: `Config`, `Issue`.
- Produces:
  - `@dataclass HarnessResult{outcome: Literal["implemented","gate_failed","needs_clarification","error"], branch:str|None, head_sha:str|None, summary:str, question:str|None, detail:str}`.
  - `def run_issue(cfg, issue) -> HarnessResult`:
    1. create a git **worktree** at `self-evolve/.work/issue-<n>` on a new branch `auto/issue-<n>` off `main`.
    2. build the harness prompt (`prompts.build_harness_prompt(issue)`) + system prompt (`prompts.HARNESS_SYSTEM`) that instruct Claude Code to: implement the issue via `superpowers:subagent-driven-development` (Codex review on RISKY/auth tasks per repo policy), run ALL gates, commit to the branch with conventional messages, and — CRUCIALLY — **do NOT deploy or touch the VPS or push to main**; if the request is genuinely ambiguous, make no changes and report `needs_clarification` with a Hebrew question; end by emitting a single JSON line `{"outcome": ..., "summary": ..., "question": ...}` as the final message.
    3. invoke headless: `claude -p "<prompt>" --output-format json --append-system-prompt "<system>" --permission-mode acceptEdits` (or the project's headless equivalent — the run is non-interactive and bounded), CWD = the worktree, with a wall-clock timeout.
    4. parse Claude Code's final JSON result → `outcome`; set `branch`/`head_sha` from git if commits were made; on a run error/timeout → `outcome="error"`.
  - `prompts.py`: `HARNESS_SYSTEM` (the guardrails: never deploy/push-main/touch-VPS/edit-denylisted-paths/secrets; work only in the worktree; the JSON-final-message contract) and `build_harness_prompt(issue) -> str` (the issue title/body/acceptance-criteria + "implement via the pipeline, gate everything, commit to the branch").

**Tests (patch the `claude` subprocess seam + git worktree helpers):** `build_harness_prompt` includes the issue number/title/body + the "do not deploy, JSON-final-message" contract; `run_issue` parses a mocked `claude` JSON result into each `outcome`; a mocked run that made commits sets `branch`/`head_sha`; a timeout/nonzero exit → `outcome="error"`; the worktree is created on `auto/issue-<n>` and cleaned up. (A REAL Claude Code run is exercised in T6's dry-run, not here.)

### Task 5: The daemon / loop orchestrator (RISKY — Codex)

**Files:**
- Create: `self-evolve/selfevolve/limits.py`, `self-evolve/selfevolve/notify.py`, `self-evolve/selfevolve/daemon.py`
- Test: `self-evolve/tests/test_daemon.py`, `self-evolve/tests/test_limits.py`

**Interfaces:**
- Consumes: all of T1–T4.
- Produces:
  - `limits.py`: `def is_paused(cfg) -> bool` (pause file exists); `def deploys_this_hour(cfg) -> int` + `def record_deploy(cfg)` (append timestamps to `deploy_count_file`, count last hour — no `Date.now` issues, use `time.time()`); `def over_rate(cfg) -> bool`.
  - `notify.py`: `def notify(cfg, text)` → `hermes send --to telegram` (best-effort; never raises into the loop).
  - `daemon.py`:
    - `def process_one(cfg) -> str` (the core, testable): select next issue (T2); if none → return `"idle"`. Claim (comment "🤖 picked up" + `building` label, notify). `result = run_issue(...)` (T4). Dispatch:
      - `needs_clarification` → comment the Hebrew question, swap `building`→`blocked`, notify, return `"blocked"`.
      - `gate_failed`/`error` → comment the detail, swap `building`→`failed`, notify, return `"failed"`.
      - `implemented` → **THE SHIP GATE (deterministic):** `viol = denylist_violations(changed_paths(main, result.head_sha), cfg.denylist)`; if `viol` → comment "blocked: touches protected paths {viol}; needs human review", swap `building`→`blocked`, notify, return `"blocked"`. Else: record the pre-deploy `prev = deployed_commit()`; merge the branch to `main` (fast-forward/rebase, fetch head_sha); `record_deploy`; `deploy(main_sha, migrated=range_has_migration(prev, sha), deleted_files=range_deleted_files(prev, sha))`; `s = smoke()`; if `s.ok` → comment "✅ shipped {sha}" + summary, close issue, label `shipped`, notify, return `"shipped"`. If NOT `s.ok` → `rollback(prev)`; comment "⚠️ smoke failed {s.checks}; ROLLED BACK to {prev}", swap `building`→`failed`, notify, return `"rolled_back"`. Always `git worktree remove` cleanup.
    - `def main(cfg)`: the loop — while True: if `is_paused` → sleep+continue; if `over_rate` → sleep+continue; `process_one`; sleep `poll_seconds`. SIGINT/SIGTERM → clean exit.

**Tests (mock github/harness/ship/limits — the orchestration decision table is the gate):** paused → `process_one` early-returns without picking; no issues → `"idle"`; `needs_clarification` result → `blocked` label + Hebrew comment, no deploy; `gate_failed` → `failed` label, no deploy; `implemented` + denylist violation → `blocked`, deploy NEVER called; `implemented` + clean + smoke ok → deploy+close+`shipped`; `implemented` + clean + smoke FAIL → `rollback(prev)` called + `failed` label (assert deploy then rollback order); over-rate → loop backs off; every branch notifies. (This is the safety-critical test — assert deploy is never called on a denylisted or gate-failed issue.)

### Task 6: Packaging + real end-to-end dry-run

**Files:**
- Create: `self-evolve/systemd/self-evolve.service`, `self-evolve/README.md`, `self-evolve/.env.example`
- Test: the full self-evolve suite green + a REAL guarded dry-run.

**Behavior:** A `systemd` unit (runs `python -m selfevolve.daemon` as a dedicated user, `Restart=on-failure`, env from a mode-600 `.env` with the GitHub token + Anthropic key + hermes config). `README.md`: setup (install `claude`/`gh` on the VPS, auth, the token scopes, the PAUSE kill-switch, the denylist, how to read the loop's activity via issue comments/Telegram) + the safety model. `.env.example`: every var (no secrets). **Dry-run verification (manual, gated):** with a `DRY_RUN=1` env that makes `ship.deploy`/`rollback` log-and-noop instead of touching the VPS: create a trivial hand-written `auto` issue (e.g. "change a Hebrew label"), run `process_one` once, confirm it implements → gates → denylist-passes → (dry) "deploys" → (dry) smoke → comments `shipped` on the issue. THEN one REAL run on a safe, reversible change (e.g. a copy tweak) with a human watching, confirming the actual deploy + smoke + a deliberately-broken change triggering a real rollback. Only after that passes is the systemd service enabled. FULL self-evolve gates (`cd self-evolve && uv run pytest`, `ruff`, `mypy`) on every commit.

---

## Self-Review

1. **Spec coverage (Phase A):** persistent daemon ✔ (T5); poll `auto` issues + claim ✔ (T2/T5); headless Claude Code implement via subagent+Codex pipeline in an isolated worktree, LLM never deploys ✔ (T4 + Global Constraints); gates-before-ship ✔ (harness returns `implemented` only on green; T4/T5); **hard denylist deterministic gate** ✔ (T1 matcher + T5 ship gate, deploy never called on violation); deploy via the established playbook ✔ (T3, reuses the memory playbook); post-deploy smoke + **auto-rollback** ✔ (T3 + T5); kill switch + budget/rate caps ✔ (T5 limits); Telegram + issue-comment notify on every outcome ✔ (T5 notify); one-at-a-time ✔ (T5 loop); the loop's own code Codex-reviewed on RISKY tasks + a guarded dry-run before enablement ✔ (T3/T4/T5 RISKY, T6 dry-run).
2. **Placeholder scan:** every task carries exact file paths, dataclass field lists, the `HarnessResult`/`SmokeResult`/`Issue` shapes, the denylist patterns, the `claude -p` invocation, and the deterministic ship-gate ordering. The one deliberately-deferred verification (a REAL Claude Code run + real deploy/rollback) is called out explicitly in T6, not hidden. No TBD.
3. **Type consistency:** `Config` (T1) threads through every module; `Issue` (T2) → `run_issue` (T4) → `process_one` (T5); `HarnessResult.outcome` values (`implemented`/`gate_failed`/`needs_clarification`/`error`) map 1:1 to `process_one`'s dispatch; `deploy`/`smoke`/`rollback`/`deployed_commit`/`range_has_migration`/`range_deleted_files` (T3) are exactly the functions `process_one` (T5) calls; the denylist matcher (T1) is consumed by the T5 ship gate.
