"""The daemon / loop orchestrator — the integration keystone of self-evolve.

`process_one` is THE deterministic ship-gate: it dispatches strictly on
`HarnessResult.outcome` (never on whether `branch`/`head_sha` happen to be
set — `selfevolve.harness` only populates those for `outcome=="implemented"`
precisely so this module can't be tricked by keying off their presence
instead). Only the `"implemented"` branch can ever reach `ship.deploy`, and
even then only after the denylist diff-check passes and the branch merges
cleanly into `cfg.base_branch` (the repo's configured deploy branch — `main`
by default, see `selfevolve.config.Config.base_branch`). Every other outcome
(`needs_clarification`, `gate_failed`, `error`, a denylist violation, a merge
failure) returns before `ship.deploy` is reachable at all.

Three git operations belong to THIS module rather than `selfevolve.harness`
or `selfevolve.ship`: diffing changed paths for the denylist check,
fast-forward-merging `cfg.base_branch` to the harness's VETTED `head_sha`
(the exact immutable commit that was denylist-checked — never the mutable
branch ref; see `_merge_to_main`), and resolving the resulting
`cfg.base_branch` sha. All three flow through the single seam `_run_git`, so
tests patch `selfevolve.daemon._run_git` and never touch the real repo.

Process-wide requirement: `main`/`process_one` must run with the OS process
cwd == `cfg.repo_root`. `selfevolve.github`'s `gh` invocations and this
module's own `git` invocations against `cfg.repo_root` both assume the
ambient `gh`/git-repo-discovery context matches `cfg.repo_root` (the `git`
calls pass `cwd=cfg.repo_root` explicitly, but `gh` has no `--repo-root`
equivalent seam here and resolves the target repo from the process's actual
cwd) — start the daemon process itself from `cfg.repo_root`.

Single-instance requirement: exactly ONE daemon process may run against a
given `cfg.repo_root` at a time. The issue claim in `process_one` (list ->
`select_next` -> add the `building` label) is a check-then-act sequence and
GitHub exposes no atomic "claim this issue" primitive, so two concurrent
daemon processes could both select and both enter the ship path for the same
issue. The design is single-daemon-per-repo (systemd is expected to run
exactly one unit); `main` additionally takes an exclusive, non-blocking
`flock` on `cfg.repo_root / "self-evolve" / ".daemon.lock"` as a backstop —
see `_acquire_lock`/`main`. This does not guard cross-host runs (only one VPS
runs the daemon).
"""

from __future__ import annotations

import fcntl
import logging
import signal
import subprocess
import time
from pathlib import Path
from types import FrameType
from typing import IO

from selfevolve import github, harness, limits, ship
from selfevolve.config import Config, load_config
from selfevolve.denylist import denylist_violations
from selfevolve.github import Issue
from selfevolve.notify import notify
from selfevolve.ship import DeployError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# git seam (diff / merge / rev-parse) — THE seam for every git operation this
# module performs directly. Tests patch `selfevolve.daemon._run_git`.
# ---------------------------------------------------------------------------


def _run_git(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def _changed_paths(cfg: Config, head_sha: str) -> list[str]:
    """Paths changed on `cfg.base_branch..head_sha`, for the denylist gate.

    Raises `RuntimeError` if the diff itself fails (e.g. an unreachable sha)
    — this is deliberately fail-closed: an undiffable range must never be
    treated as "no violations found", it must abort the ship (the caller,
    `process_one`, is only invoked from within a try/except that routes any
    exception to a safe `"failed"` outcome without ever reaching `deploy`).

    `--no-renames` is deliberate and load-bearing, not cosmetic: with rename
    detection on (git's default), `git mv backend/app/services/auth.py
    backend/app/api_auth.py` shows up in `--name-only` output as ONLY the new
    path — the denylisted OLD path vanishes from the diff entirely, so
    `denylist_violations` never sees it and the gate passes a protected-file
    change straight through. `--no-renames` forces git to report a rename as
    delete(old path)+add(new path) instead, so the denylisted source path is
    always visible to this NOT-LLM-trusted safety gate.
    """
    result = _run_git(
        ["diff", "--no-renames", "--name-only", f"{cfg.base_branch}..{head_sha}"],
        cwd=cfg.repo_root,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"git diff {cfg.base_branch}..{head_sha} failed (exit {result.returncode}): "
            f"{result.stderr.strip()}"
        )
    return [line for line in result.stdout.splitlines() if line]


def _merge_to_main(cfg: Config, head_sha: str) -> str | None:
    """Fast-forward `cfg.base_branch` to the VETTED `head_sha` and return the
    resulting `cfg.base_branch` sha.

    Deliberately merges the exact, immutable commit sha that was diffed by
    `_changed_paths`/denylist-checked — NEVER the mutable branch ref. The
    branch tip can move (a retry, a stray push, a bug) between the moment
    `_changed_paths(cfg, head_sha)` vets it and the moment we merge; merging
    the branch name instead of the sha would deploy whatever the branch
    happens to point at THEN, which may include commits nobody vetted. By
    passing `head_sha` straight to `git merge --ff-only`, what lands on
    `cfg.base_branch` is provably identical to what was denylist-checked.

    Returns `None` on ANY failure — checkout failure, an unresolvable sha, a
    non-fast-forward (diverged/conflicting) merge, or a rev-parse failure —
    so the caller treats it exactly like a merge conflict: no deploy,
    `failed` label. `--ff-only` is deliberate: the harness always branches
    off `cfg.base_branch` inside a throwaway worktree (see
    `selfevolve.harness._work_dir`/`run_issue`), so under the loop's
    one-issue-at-a-time invariant this is always a fast-forward unless
    `cfg.base_branch` moved out from under it (a human pushed, or a bug) — in
    which case failing closed, rather than auto-merging, is the safe
    behavior.
    """
    checkout = _run_git(["checkout", cfg.base_branch], cwd=cfg.repo_root)
    if checkout.returncode != 0:
        return None
    merge = _run_git(["merge", "--ff-only", head_sha], cwd=cfg.repo_root)
    if merge.returncode != 0:
        return None
    rev = _run_git(["rev-parse", cfg.base_branch], cwd=cfg.repo_root)
    if rev.returncode != 0:
        return None
    return rev.stdout.strip()


def _cleanup_worktree(cfg: Config) -> None:
    """Leak-safety net: `selfevolve.harness.run_issue` already removes its
    own worktree in a `finally`, so this is normally a no-op; `worktree
    prune` tolerates there being nothing left to prune."""
    _run_git(["worktree", "prune"], cwd=cfg.repo_root)


# ---------------------------------------------------------------------------
# process_one — the decision table
# ---------------------------------------------------------------------------


def _safe_gh(cfg: Config, description: str, fn, *args) -> None:
    """Run one `gh`-backed `selfevolve.github` call, swallowing
    `CalledProcessError` — a `gh` outage/rate-limit/transient error while
    commenting or (re)labeling during failure/blocked reporting must never
    propagate out of `process_one` and must never stop the REST of the
    reporting sequence (notably the best-effort label swap to
    failed/blocked) from being attempted. Logged and notified either way,
    on a strictly best-effort basis (if `notify` itself fails, that's
    already swallowed by `selfevolve.notify.notify`).

    Deliberately scoped to `CalledProcessError` only — any other exception
    (a bug in this module) is left to propagate, same as before.
    """
    try:
        fn(*args)
    except subprocess.CalledProcessError as exc:
        logger.warning("gh call failed (%s): %s", description, exc)
        notify(cfg, f"self-evolve: gh call failed ({description}): {exc}")


def _swap_label(cfg: Config, number: int, *, remove: str, add: str) -> None:
    _safe_gh(cfg, f"remove-label {remove!r} on #{number}", github.remove_label, cfg, number, remove)
    _safe_gh(cfg, f"add-label {add!r} on #{number}", github.add_label, cfg, number, add)


def _blocked(cfg: Config, number: int, comment_body: str, notify_text: str) -> str:
    _safe_gh(cfg, f"comment on #{number}", github.comment, cfg, number, comment_body)
    _swap_label(cfg, number, remove=cfg.labels.building, add=cfg.labels.blocked)
    notify(cfg, notify_text)
    return "blocked"


def _failed(cfg: Config, number: int, comment_body: str, notify_text: str) -> str:
    _safe_gh(cfg, f"comment on #{number}", github.comment, cfg, number, comment_body)
    _swap_label(cfg, number, remove=cfg.labels.building, add=cfg.labels.failed)
    notify(cfg, notify_text)
    return "failed"


def _rollback_and_report(cfg: Config, number: int, prev: str, reason: str) -> str:
    """Attempt `ship.rollback(cfg, prev)`; report the outcome either way.

    Never lets a `DeployError` from the rollback itself escape — if even the
    rollback fails, this still resolves to a safe `"failed"` (comment +
    label + notify), rather than crashing `process_one`/the loop. Nor does
    it let a `gh` `CalledProcessError` from the reporting escape — see
    `_safe_gh`.
    """
    try:
        ship.rollback(cfg, prev)
    except DeployError as rollback_exc:
        return _failed(
            cfg,
            number,
            f"{reason}; rollback to {prev} ALSO failed: {rollback_exc}",
            f"issue #{number}: rollback FAILED after {reason}",
        )
    _safe_gh(
        cfg,
        f"comment on #{number}",
        github.comment,
        cfg,
        number,
        f"{reason}; ROLLED BACK to {prev}",
    )
    _swap_label(cfg, number, remove=cfg.labels.building, add=cfg.labels.failed)
    notify(cfg, f"issue #{number}: rolled back to {prev} ({reason})")
    return "rolled_back"


def process_one(cfg: Config) -> str:
    """Pick one eligible `auto`-labeled issue and drive it end-to-end.

    Returns one of: "idle", "blocked", "failed", "shipped", "rolled_back".
    Dispatches strictly on `HarnessResult.outcome` — see module docstring.
    """
    issues = github.list_open_auto_issues(cfg)
    issue: Issue | None = github.select_next(issues, cfg)
    if issue is None:
        return "idle"

    number = issue.number

    # CLAIM.
    github.comment(cfg, number, "\U0001f916 picked up — implementing")
    github.add_label(cfg, number, cfg.labels.building)
    notify(cfg, f"issue #{number}: picked up — {issue.title}")

    result = harness.run_issue(cfg, issue)

    try:
        if result.outcome == "needs_clarification":
            return _blocked(
                cfg,
                number,
                result.question or "",
                f"issue #{number}: needs clarification",
            )

        if result.outcome in ("gate_failed", "error"):
            return _failed(
                cfg,
                number,
                result.detail,
                f"issue #{number}: {result.outcome}",
            )

        # Only remaining EXPECTED outcome is "implemented" — the
        # deterministic ship gate. This must be a real `if` guard, not an
        # `assert`: asserts are stripped under `PYTHONOPTIMIZE=1`/`python
        # -O`, which would let an unexpected outcome value fall straight
        # through into the code below and be treated as implemented. Any
        # outcome outside the known set (a harness bug, a future outcome
        # literal added to `harness.Outcome` without updating this module,
        # etc.) must fail closed here instead.
        if result.outcome != "implemented":
            return _failed(
                cfg,
                number,
                f"unexpected outcome {result.outcome!r} — needs human review",
                f"issue #{number}: unexpected outcome {result.outcome!r}",
            )

        # `head_sha`/`branch` are populated ONLY for outcome=="implemented"
        # per `selfevolve.harness.run_issue`'s contract, but a falsy/empty
        # value (e.g. `head_sha == ""`) must still fail closed here rather
        # than being trusted — an empty `head_sha` would make
        # `_changed_paths`'s `{cfg.base_branch}..{head_sha}` diff degrade to
        # `{cfg.base_branch}..HEAD`,
        # silently vetting the wrong range. Real `if` guards, not asserts,
        # for the same PYTHONOPTIMIZE reason as above.
        if not result.head_sha or not result.branch:
            return _failed(
                cfg,
                number,
                "outcome='implemented' but head_sha/branch is empty — needs human review",
                f"issue #{number}: implemented result missing head_sha/branch",
            )
        head_sha = result.head_sha
        branch = result.branch

        # Fail-closed: any unexpected exception while diffing/checking the
        # denylist or resolving the pre-deploy commit (a git seam failure,
        # an unreachable VPS for `deployed_commit`, etc.) must still resolve
        # to a labeled, commented `"failed"` outcome — never propagate out
        # of `process_one` and leave the issue stuck on `building` forever
        # with `ship.deploy` never having been reached.
        try:
            changed = _changed_paths(cfg, head_sha)
            violations = denylist_violations(changed, cfg.denylist)
            if violations:
                return _blocked(
                    cfg,
                    number,
                    f"blocked: touches protected paths {violations}; needs human review",
                    f"issue #{number}: blocked — denylist violation {violations}",
                )

            prev = ship.deployed_commit(cfg)
        except Exception as exc:
            return _failed(
                cfg,
                number,
                f"pre-deploy check failed: {exc!r} — needs human review",
                f"issue #{number}: pre-deploy check failed",
            )

        # Merge the VETTED sha (not the mutable branch — see
        # `_merge_to_main`'s docstring), so what deploys is provably exactly
        # what `_changed_paths` just diffed/denylist-checked above.
        sha = _merge_to_main(cfg, head_sha)
        if sha is None:
            return _failed(
                cfg,
                number,
                f"merge of {head_sha} (branch {branch}) into {cfg.base_branch} failed "
                "— needs human review",
                f"issue #{number}: merge to {cfg.base_branch} failed",
            )

        # Compute the deploy-shape flags BEFORE anything touches production
        # and BEFORE this is wrapped in the rollback-on-`DeployError` try
        # below. `range_has_migration`/`range_deleted_files` are just git
        # diffs — if the diff itself fails (an unreachable/garbled range),
        # NOTHING has been deployed yet, so this must fail closed WITHOUT
        # calling `ship.rollback`: a rollback here would be spurious —
        # redeploying `prev` to production for no reason when production was
        # never touched in the first place.
        try:
            migrated = ship.range_has_migration(prev, sha)
            deleted_files = ship.range_deleted_files(prev, sha)
        except DeployError as exc:
            return _failed(
                cfg,
                number,
                f"pre-deploy diff check failed: {exc} — needs human review",
                f"issue #{number}: pre-deploy diff check failed",
            )

        # From here on, `ship.deploy`/`ship.smoke` genuinely touch
        # production — this is the ONLY block whose `DeployError` triggers
        # `_rollback_and_report`.
        try:
            limits.record_deploy(cfg)
            ship.deploy(cfg, sha, migrated=migrated, deleted_files=deleted_files)
            smoke_result = ship.smoke(cfg)
        except DeployError as exc:
            return _rollback_and_report(cfg, number, prev, f"deploy error: {exc}")

        if smoke_result.ok:
            github.comment(cfg, number, f"✅ shipped {sha}\n\n{result.summary}")
            github.close(cfg, number)
            _swap_label(cfg, number, remove=cfg.labels.building, add=cfg.labels.shipped)
            notify(cfg, f"issue #{number}: shipped {sha}")
            return "shipped"

        return _rollback_and_report(
            cfg, number, prev, f"⚠️ smoke failed {smoke_result.checks}"
        )
    finally:
        _cleanup_worktree(cfg)


# ---------------------------------------------------------------------------
# single-instance lock — the TOCTOU backstop for the issue-claim race
# ---------------------------------------------------------------------------


def _lock_path(cfg: Config) -> Path:
    return cfg.repo_root / "self-evolve" / ".daemon.lock"


def _acquire_lock(cfg: Config) -> IO[str] | None:
    """Try to take an exclusive, non-blocking `flock` on `_lock_path(cfg)`.

    Returns the open file handle on success — the caller MUST keep a
    reference to it for the life of the process; the lock is released when
    the handle is closed or garbage-collected (i.e. at process exit at the
    latest). Returns `None` if another process already holds the lock
    (`flock(..., LOCK_NB)` raises `BlockingIOError`, a subclass of
    `OSError`) — this function never blocks waiting for the lock, by design:
    a second daemon instance must fail fast, not queue up behind the first.
    """
    lock_path = _lock_path(cfg)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_path.open("w")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    return fh


# ---------------------------------------------------------------------------
# main — the persistent loop
# ---------------------------------------------------------------------------

_stop_requested = False


def _handle_stop_signal(signum: int, frame: FrameType | None) -> None:
    global _stop_requested
    _stop_requested = True


def main(cfg: Config) -> None:
    """The persistent loop: paused/over-rate back off; otherwise
    `process_one` once per `cfg.poll_seconds`. SIGINT/SIGTERM set a flag for
    a clean exit at the top of the next iteration (never mid-`process_one`).

    Must be started with the OS process cwd == `cfg.repo_root` — see the
    module docstring.

    SINGLE-INSTANCE: exactly one daemon process may run against a given
    `cfg.repo_root` at a time — see the module docstring for why
    (`process_one`'s issue claim is check-then-act with no atomic GitHub
    primitive). systemd is expected to enforce this by running exactly one
    unit; as a backstop, `main` takes an exclusive non-blocking `flock` on
    `cfg.repo_root / "self-evolve" / ".daemon.lock"` for the process
    lifetime before entering the loop. If the lock is already held, `main`
    logs + notifies and returns immediately WITHOUT running the loop — it
    never spins up a second concurrent loop, not even briefly.
    """
    lock = _acquire_lock(cfg)
    if lock is None:
        message = (
            f"daemon: another instance already holds {_lock_path(cfg)} — "
            "refusing to start a second loop"
        )
        print(message)
        notify(cfg, message)
        return

    global _stop_requested
    _stop_requested = False
    signal.signal(signal.SIGINT, _handle_stop_signal)
    signal.signal(signal.SIGTERM, _handle_stop_signal)

    while not _stop_requested:
        if limits.is_paused(cfg):
            time.sleep(cfg.poll_seconds)
            continue
        if limits.over_rate(cfg):
            time.sleep(cfg.poll_seconds)
            continue
        try:
            process_one(cfg)
        except Exception as exc:  # crash-proof: one bad issue never kills the loop
            try:
                notify(cfg, f"daemon: unexpected error in process_one: {exc!r}")
            except Exception:
                pass
        time.sleep(cfg.poll_seconds)


if __name__ == "__main__":
    # Entry point for `python -m selfevolve.daemon` (see
    # self-evolve/systemd/self-evolve.service). Must be started with the OS
    # process cwd == the intended `cfg.repo_root` — see the module docstring
    # for why (`gh`/`git` context resolution).
    main(load_config())
