# self-evolve

A persistent daemon that turns `auto`-labeled GitHub issues into implemented,
gated, deployed code changes on the live VPS — with no human in the
implement-to-ship loop for anything that clears the deterministic safety
gates. It polls for the oldest eligible open issue, hands it to a headless
Claude Code run in an isolated git worktree to implement + test + commit, then
(if that run reports success) runs a hard, non-LLM-trusted denylist check on
the diff, merges the vetted commit into `main`, deploys it to the VPS, runs a
post-deploy smoke test, and auto-rolls-back on any deploy or smoke failure —
reporting every step as both a GitHub issue comment and a Telegram message.

## The safety model

The one sentence that matters: **the LLM implements, gates, and commits —
it never deploys.** Everything from "merge the vetted commit" onward is
deterministic Python (`selfevolve/ship.py`, invoked only by
`selfevolve/daemon.py`), not something the LLM decides or triggers.

The pipeline, in order:

1. **Claim** — `selfevolve/daemon.py:process_one` lists open issues labeled
   `auto` (`selfevolve/config.py:Labels.auto`), picks the oldest one not
   already `hold`/`blocked`/`building`, comments, and labels it `building`.
2. **Implement (LLM, sandboxed)** — `selfevolve/harness.py:run_issue` runs
   `claude -p ...` headlessly inside a throwaway `git worktree` on a
   throwaway branch (`auto/issue-<n>`). The LLM implements the issue, runs
   the full gate suite (backend/frontend tests, lint, etc. — whatever the
   repo's own gates are), and commits. It reports a structured outcome:
   `implemented`, `gate_failed`, `needs_clarification`, or `error`. It
   never touches `main`, never pushes, never SSHes to the VPS.
3. **Deterministic ship-gate** — `process_one` dispatches strictly on that
   outcome. Only `implemented` can reach the deploy path; every other
   outcome (including anything unrecognized — fails closed) resolves to a
   safe `blocked`/`failed` comment+label+notify and stops there.
4. **Hard denylist gate** — before anything is merged, `process_one` diffs
   `main..<head_sha>` and checks every changed path against
   `cfg.denylist` (`selfevolve/denylist.py:denylist_violations`) — a plain
   Python `fnmatch` check, not something the LLM can be argued out of. Any
   match blocks the ship, labels the issue `blocked`, and flags it for a
   human. See "The denylist" below for the current pattern list.
5. **Merge the VETTED sha** — `main` is fast-forwarded (`--ff-only`) to the
   exact immutable commit sha that was diffed above — never the mutable
   branch ref — so what deploys is provably identical to what was
   denylist-checked.
6. **Deploy** — `selfevolve/ship.py:deploy` ships the merged commit to the
   VPS via `git archive | ssh <vps_host> tar -x`, rebuilds
   frontend/backend, and (only for denylisted-and-human-approved migration
   changes) runs `alembic upgrade head`.
7. **Smoke test + auto-rollback** — `selfevolve/ship.py:smoke` checks the
   app root, the signup endpoint, a real login-with-wrong-password
   regression check, and a clean backend log. Any deploy error or smoke
   failure triggers `selfevolve/ship.py:rollback` back to the previously
   deployed sha, and the issue is commented + labeled `failed` either way.
8. **Report** — every outcome (picked up / blocked / failed / shipped /
   rolled back) is both commented on the GitHub issue and pushed to
   Telegram via `hermes` (`selfevolve/notify.py`) — best-effort; a
   Telegram/hermes outage never blocks or crashes the loop.

Coarse safety valves that gate the loop **before** it ever calls
`process_one` (`selfevolve/limits.py`):

- **PAUSE kill-switch** — `selfevolve.limits.is_paused` checks for a file at
  `cfg.pause_file` (default `self-evolve/PAUSE`). If it exists, the loop
  sleeps and retries without picking up any issue.
- **Deploy rate cap** — `selfevolve.limits.over_rate`: no more than
  `cfg.max_deploys_per_hour` (default 4) deploys in a trailing 3600-second
  window (`cfg.deploy_count_file`, default `self-evolve/.deploy_count`).

And one structural safety property: **single-instance.**
`selfevolve/daemon.py:main` takes an exclusive, non-blocking `flock` on
`<repo_root>/self-evolve/.daemon.lock` before entering the loop, and refuses
to start (logs + notifies, then returns) if another instance already holds
it. This exists because the issue-claim (`list` → `select_next` → add
`building` label) is check-then-act with no atomic GitHub primitive — two
concurrent daemons could otherwise both claim the same issue. systemd is
expected to enforce single-instance too (one enabled unit); the flock is the
backstop, not the only mechanism.

## The denylist

`selfevolve/config.py:DEFAULT_DENYLIST` — matched with `fnmatch`-style
globbing (`**` = any depth) against every path in the shipped diff by
`selfevolve/denylist.py:denylist_violations`:

```
deploy/.env
**/*secret*
deploy/**
.github/**
backend/app/services/auth.py
backend/app/api/oauth.py
backend/app/api/signup.py
backend/app/api/password_reset.py
backend/app/core/security.py
backend/app/models/user.py
**/self-evolve/**
**/migrations/versions/**
```

In short: secrets, deploy infra, CI config, the auth/security/signup code
paths, self-evolve's own code (it must not modify itself), and database
migrations. A match doesn't fail the run — it blocks the *ship*, labels the
issue `blocked`, and comments what was touched, so a human decides whether
to hand-review and merge it.

**To (deliberately) extend the denylist:** edit
`DEFAULT_DENYLIST` in `selfevolve/config.py` and add/update the matching
test cases in `tests/test_denylist.py`/`tests/test_config.py`. Patterns are
plain `fnmatch` globs against repo-relative paths (see
`selfevolve/denylist.py`'s module docstring for the one wrinkle: a
leading `**/` pattern is tried both with and without that prefix, so it
matches both nested and repo-root paths). This is a deliberately manual,
reviewed edit — there is no env var or runtime flag to change it, by design.

## Setup

Run on the box that will host the daemon (a real git checkout — see
"Running" below):

1. **Install and authenticate `claude` (Claude Code CLI).** The daemon
   invokes it headlessly (`claude -p ... --output-format json
   --permission-mode bypassPermissions`, see `selfevolve/harness.py`) — the
   agent runs unrestricted inside its isolated throwaway worktree (it cannot
   deploy; the deterministic ship-gate + denylist + smoke + auto-rollback are
   the production boundary). This must
   be real Claude with real coding capability — set `ANTHROPIC_API_KEY` in
   the environment (see `.env.example`) and verify with:
   ```
   claude -p "say hi" --output-format json
   ```
2. **Install and authenticate `gh` (GitHub CLI).** The daemon shells out to
   `gh issue list/comment/edit/close` (`selfevolve/github.py`). Authenticate
   non-interactively via a token in `GH_TOKEN` (see `.env.example`) with
   **`repo` and `issues` scopes** — enough to list/comment/label/close
   issues and read repo content for diffing. A fine-grained PAT scoped to
   just this repo's contents (read) + issues (read/write) is preferable to
   a broad classic token. Verify with:
   ```
   gh issue list --label auto --state open
   ```
3. **Confirm the Anthropic API key and GitHub token are both real,
   non-expired, and scoped correctly** before ever running the loop against
   a real repo — an auth failure mid-run surfaces as a `harness` `error`
   outcome or a `gh` `CalledProcessError`, not a helpful message.
4. **Install/authenticate `hermes`** for Telegram notifications
   (`selfevolve/notify.py`) — it reads its own config, not
   `SELF_EVOLVE_*` vars; see `.env.example` for the one-line verify command.
5. **The working directory must be a real `git checkout`** (see "Running").
6. **Set `SELF_EVOLVE_BASE_BRANCH` to this repo's actual deploy branch** —
   the daemon branches worktrees off it, diffs implementations against it
   for the denylist gate, and fast-forward-merges into it before deploying.
   Defaults to `"main"`, but this repo deploys `pdm_v0.1`, not `main` — set
   `SELF_EVOLVE_BASE_BRANCH=pdm_v0.1` (see `.env.example`). Getting this
   wrong means the loop branches/diffs/merges against the wrong branch
   entirely.
7. Copy `self-evolve/.env.example` to `self-evolve/.env`, fill in real
   values, and `chmod 600` it.

## Running

Either via systemd (recommended for the always-on VPS deployment):

```
sudo cp self-evolve/systemd/self-evolve.service /etc/systemd/system/
# edit the CHANGE-ME placeholders (paths, user) in that file first
sudo systemctl daemon-reload
sudo systemctl enable self-evolve.service
sudo systemctl start self-evolve.service     # only after the guarded
                                              # dry-run + one supervised
                                              # real run have both passed
```

Or directly, for local testing or a one-off foreground run:

```
cd self-evolve && uv run python -m selfevolve.daemon
```

Either way, **the process's OS cwd must equal the intended
`cfg.repo_root`** — `gh`'s CLI resolves its target repo from the ambient
process cwd (no `--repo-root` flag exists), and this repo root **must be a
real `git clone`**, not the VPS's plain `git archive`-extracted `/root/pdm`
tree that `ship.deploy` ships *to*. Those are two separate directories on
the same box; conflating them will break both `gh` issue operations and the
daemon's own `git diff`/`git merge` calls in `selfevolve/daemon.py`.

## Operating

- **PAUSE kill-switch:** `touch self-evolve/PAUSE` (or the path in
  `SELF_EVOLVE_PAUSE_FILE` if overridden) to halt the loop between issues
  with no code change and no systemd restart. Remove the file to resume.
- **Exclude a single issue:** label it `hold` — `selfevolve.github:select_next`
  skips any issue labeled `hold`, `blocked`, or `building`.
- **Watch activity:** every pick/block/fail/ship/rollback is both commented
  on the originating GitHub issue and sent to Telegram (`hermes`, chat id
  `cfg.telegram_chat`) — no separate dashboard or log file to tail.
- **No-write rehearsal (`DRY_RUN`):** set `SELF_EVOLVE_DRY_RUN=1` (or
  `true`/`yes`/`on`) and `selfevolve.ship.deploy` — and therefore `rollback`,
  which calls `deploy` — logs the exact step sequence it *would* run and
  returns without any real ssh/subprocess call to the VPS. Read-only calls
  (`ship.smoke`, `ship.deployed_commit`) are **not** gated by this flag and
  still hit the real VPS, so a dry-run rehearsal can still observe real
  live state while never writing to it. This is how the loop's own
  implement→gate→(dry) deploy→(dry) smoke→comment path gets exercised
  end-to-end before the first real deploy is ever allowed to happen.

## Tests

```
cd self-evolve && uv run pytest -q
```

Every module funnels its subprocess calls through exactly one private seam
(`selfevolve.ship._run`, `selfevolve.github._run_gh`,
`selfevolve.harness._run_git`/`_run_claude`, `selfevolve.daemon._run_git`,
`selfevolve.notify._run`) — tests patch that one name per module and never
touch the real network, VPS, `claude` binary, or GitHub.
