"""The daemon / loop orchestrator — the integration keystone of self-evolve.

`process_one` is THE deterministic ship-gate: it dispatches strictly on
`HarnessResult.outcome` (never on whether `branch`/`head_sha` happen to be
set — `selfevolve.harness` only populates those for `outcome=="implemented"`
precisely so this module can't be tricked by keying off their presence
instead). Only the `"implemented"` branch can ever reach `ship.deploy`, and
even then only after the denylist diff-check passes and the branch merges
cleanly into `main`. Every other outcome (`needs_clarification`,
`gate_failed`, `error`, a denylist violation, a merge failure) returns
before `ship.deploy` is reachable at all.

Three git operations belong to THIS module rather than `selfevolve.harness`
or `selfevolve.ship`: diffing changed paths for the denylist check,
fast-forward-merging the harness's branch into `main`, and resolving the
resulting `main` sha. All three flow through the single seam `_run_git`, so
tests patch `selfevolve.daemon._run_git` and never touch the real repo.

Process-wide requirement: `main`/`process_one` must run with the OS process
cwd == `cfg.repo_root`. `selfevolve.github`'s `gh` invocations and this
module's own `git` invocations against `cfg.repo_root` both assume the
ambient `gh`/git-repo-discovery context matches `cfg.repo_root` (the `git`
calls pass `cwd=cfg.repo_root` explicitly, but `gh` has no `--repo-root`
equivalent seam here and resolves the target repo from the process's actual
cwd) — start the daemon process itself from `cfg.repo_root`.
"""

from __future__ import annotations

import signal
import subprocess
import time
from pathlib import Path
from types import FrameType

from selfevolve import github, harness, limits, ship
from selfevolve.config import Config
from selfevolve.denylist import denylist_violations
from selfevolve.github import Issue
from selfevolve.notify import notify
from selfevolve.ship import DeployError

# ---------------------------------------------------------------------------
# git seam (diff / merge / rev-parse) — THE seam for every git operation this
# module performs directly. Tests patch `selfevolve.daemon._run_git`.
# ---------------------------------------------------------------------------


def _run_git(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def _changed_paths(cfg: Config, head_sha: str) -> list[str]:
    """Paths changed on `main..head_sha`, for the denylist gate.

    Raises `RuntimeError` if the diff itself fails (e.g. an unreachable sha)
    — this is deliberately fail-closed: an undiffable range must never be
    treated as "no violations found", it must abort the ship (the caller,
    `process_one`, is only invoked from within a try/except that routes any
    exception to a safe `"failed"` outcome without ever reaching `deploy`).
    """
    result = _run_git(["diff", "--name-only", f"main..{head_sha}"], cwd=cfg.repo_root)
    if result.returncode != 0:
        raise RuntimeError(
            f"git diff main..{head_sha} failed (exit {result.returncode}): "
            f"{result.stderr.strip()}"
        )
    return [line for line in result.stdout.splitlines() if line]


def _merge_to_main(cfg: Config, branch: str) -> str | None:
    """Fast-forward `main` to `branch` and return the resulting `main` sha.

    Returns `None` on ANY failure — checkout failure, a non-fast-forward
    (diverged/conflicting) merge, or a rev-parse failure — so the caller
    treats it exactly like a merge conflict: no deploy, `failed` label.
    `--ff-only` is deliberate: the harness always branches off `main` inside
    a throwaway worktree (see `selfevolve.harness._work_dir`/`run_issue`),
    so under the loop's one-issue-at-a-time invariant this is always a
    fast-forward unless `main` moved out from under it (a human pushed, or a
    bug) — in which case failing closed, rather than auto-merging, is the
    safe behavior.
    """
    checkout = _run_git(["checkout", "main"], cwd=cfg.repo_root)
    if checkout.returncode != 0:
        return None
    merge = _run_git(["merge", "--ff-only", branch], cwd=cfg.repo_root)
    if merge.returncode != 0:
        return None
    rev = _run_git(["rev-parse", "main"], cwd=cfg.repo_root)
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


def _swap_label(cfg: Config, number: int, *, remove: str, add: str) -> None:
    github.remove_label(cfg, number, remove)
    github.add_label(cfg, number, add)


def _blocked(cfg: Config, number: int, comment_body: str, notify_text: str) -> str:
    github.comment(cfg, number, comment_body)
    _swap_label(cfg, number, remove=cfg.labels.building, add=cfg.labels.blocked)
    notify(cfg, notify_text)
    return "blocked"


def _failed(cfg: Config, number: int, comment_body: str, notify_text: str) -> str:
    github.comment(cfg, number, comment_body)
    _swap_label(cfg, number, remove=cfg.labels.building, add=cfg.labels.failed)
    notify(cfg, notify_text)
    return "failed"


def _rollback_and_report(cfg: Config, number: int, prev: str, reason: str) -> str:
    """Attempt `ship.rollback(cfg, prev)`; report the outcome either way.

    Never lets a `DeployError` from the rollback itself escape — if even the
    rollback fails, this still resolves to a safe `"failed"` (comment +
    label + notify), rather than crashing `process_one`/the loop.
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
    github.comment(cfg, number, f"{reason}; ROLLED BACK to {prev}")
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

        # Only remaining outcome is "implemented" — the deterministic ship
        # gate. `head_sha`/`branch` are guaranteed non-None here (see
        # `selfevolve.harness.run_issue`'s docstring: they are populated
        # ONLY for outcome=="implemented").
        assert result.outcome == "implemented"
        assert result.head_sha is not None
        assert result.branch is not None

        # Fail-closed: any unexpected exception while diffing/checking the
        # denylist or resolving the pre-deploy commit (a git seam failure,
        # an unreachable VPS for `deployed_commit`, etc.) must still resolve
        # to a labeled, commented `"failed"` outcome — never propagate out
        # of `process_one` and leave the issue stuck on `building` forever
        # with `ship.deploy` never having been reached.
        try:
            changed = _changed_paths(cfg, result.head_sha)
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

        sha = _merge_to_main(cfg, result.branch)
        if sha is None:
            return _failed(
                cfg,
                number,
                f"merge of {result.branch} into main failed — needs human review",
                f"issue #{number}: merge to main failed",
            )

        try:
            limits.record_deploy(cfg)
            ship.deploy(
                cfg,
                sha,
                migrated=ship.range_has_migration(prev, sha),
                deleted_files=ship.range_deleted_files(prev, sha),
            )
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
    """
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
