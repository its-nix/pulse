"""Tests for selfevolve.daemon — the loop orchestrator and its deterministic
ship-gate. THIS is the safety-critical decision table: `process_one` must
dispatch strictly on `HarnessResult.outcome`, and `ship.deploy` must be
provably UNREACHABLE on every non-"implemented" outcome, on a denylist
violation, and on a merge failure.

Every test patches:
- `selfevolve.daemon.github.*` (never the real `gh` CLI)
- `selfevolve.daemon.harness.run_issue` (never the real `claude` binary)
- `selfevolve.daemon.ship.*` (never the real VPS/network)
- `selfevolve.daemon.limits.*` (never real files/wall clock, except where a
  test targets `limits` itself — that's in test_limits.py)
- `selfevolve.daemon.notify` (never the real `hermes` binary)
- `selfevolve.daemon._run_git` (never the real repo's git state)

`TestLock` exercises the real `fcntl.flock`-based `_acquire_lock` against a
`tmp_path`-backed lock file (no seam to patch there — flock IS the seam);
`TestMainRefusesSecondInstance` patches `selfevolve.daemon._acquire_lock`
itself to drive `main`'s refuse-to-start-a-second-loop path.
"""

from __future__ import annotations

import subprocess
from unittest.mock import DEFAULT, patch

import pytest

import selfevolve.daemon as daemon_module
from selfevolve.config import Config
from selfevolve.daemon import process_one
from selfevolve.github import Issue
from selfevolve.harness import HarnessResult
from selfevolve.ship import DeployError, SmokeResult


@pytest.fixture
def cfg(tmp_path) -> Config:
    return Config(repo_root=tmp_path)


@pytest.fixture
def issue() -> Issue:
    return Issue(
        number=7,
        title="Add a widget counter",
        body="body",
        labels=["auto"],
        created_at="2024-01-01T00:00:00Z",
    )


def _result(
    outcome: str,
    *,
    branch: str | None = None,
    head_sha: str | None = None,
    summary: str = "did the thing",
    question: str | None = None,
    detail: str = "",
) -> HarnessResult:
    return HarnessResult(
        outcome=outcome,
        branch=branch,
        head_sha=head_sha,
        summary=summary,
        question=question,
        detail=detail,
    )


def _proc(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


class _GitRecorder:
    """Answers the three git operations `process_one` performs directly:
    the denylist diff, the fast-forward merge (checkout + merge + rev-parse),
    and `worktree prune` cleanup."""

    def __init__(
        self,
        *,
        diff_paths: str = "",
        checkout_ok: bool = True,
        merge_ok: bool = True,
        rev_parse_sha: str = "mergedsha",
        base_branch: str = "main",
    ):
        self.diff_paths = diff_paths
        self.checkout_ok = checkout_ok
        self.merge_ok = merge_ok
        self.rev_parse_sha = rev_parse_sha
        self.base_branch = base_branch
        self.calls: list[tuple[list[str], object]] = []

    def __call__(self, args: list[str], *, cwd) -> subprocess.CompletedProcess:
        self.calls.append((args, cwd))
        if args[:3] == ["diff", "--no-renames", "--name-only"]:
            return _proc(0, stdout=self.diff_paths)
        if args == ["checkout", self.base_branch]:
            return _proc(0 if self.checkout_ok else 1, stderr="" if self.checkout_ok else "checkout failed")
        if args[:2] == ["merge", "--ff-only"]:
            return _proc(0 if self.merge_ok else 1, stderr="" if self.merge_ok else "not a fast-forward")
        if args == ["rev-parse", self.base_branch]:
            return _proc(0, stdout=f"{self.rev_parse_sha}\n")
        if args == ["worktree", "prune"]:
            return _proc(0)
        raise AssertionError(f"unexpected git args: {args}")


def _patch_github(issue: Issue | None):
    """Context manager yielding (list_mock, select_mock, comment_mock,
    add_label_mock, remove_label_mock, close_mock)."""
    return patch.multiple(
        "selfevolve.daemon.github",
        list_open_auto_issues=lambda cfg: [issue] if issue else [],
        select_next=lambda issues, cfg: issue,
        comment=DEFAULT,
        add_label=DEFAULT,
        remove_label=DEFAULT,
        close=DEFAULT,
    )


# ---------------------------------------------------------------------------
# idle / claim
# ---------------------------------------------------------------------------


class TestIdle:
    def test_no_eligible_issue_returns_idle_and_never_claims(self, cfg):
        with _patch_github(None) as gh, patch(
            "selfevolve.daemon.harness.run_issue"
        ) as mock_run_issue, patch("selfevolve.daemon.notify") as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "idle"
        gh["comment"].assert_not_called()
        gh["add_label"].assert_not_called()
        mock_run_issue.assert_not_called()
        mock_notify.assert_not_called()


class TestClaim:
    def test_picks_up_issue_comments_labels_and_notifies_before_dispatch(self, cfg, issue):
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue", return_value=_result("gate_failed", detail="red")
        ), patch("selfevolve.daemon.notify") as mock_notify:
            process_one(cfg)

        # first comment call is the claim; first add_label call is `building`
        assert gh["comment"].call_args_list[0].args[0] == cfg
        assert gh["comment"].call_args_list[0].args[1] == issue.number
        assert gh["add_label"].call_args_list[0].args == (cfg, issue.number, cfg.labels.building)
        assert mock_notify.called


# ---------------------------------------------------------------------------
# needs_clarification / gate_failed / error — deploy must be UNREACHABLE
# ---------------------------------------------------------------------------


class TestNeedsClarification:
    def test_blocked_label_hebrew_comment_no_deploy(self, cfg, issue):
        hebrew_question = "מה בדיוק אתה רוצה שאני אעשה?"
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("needs_clarification", question=hebrew_question),
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.notify"
        ) as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "blocked"
        comment_bodies = [c.args[2] for c in gh["comment"].call_args_list]
        assert hebrew_question in comment_bodies
        gh["remove_label"].assert_any_call(cfg, issue.number, cfg.labels.building)
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.blocked)
        mock_deploy.assert_not_called()
        assert mock_notify.called


class TestGateFailed:
    def test_failed_label_detail_comment_no_deploy(self, cfg, issue):
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("gate_failed", detail="pytest failed: 3 errors"),
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.notify"
        ) as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "failed"
        comment_bodies = [c.args[2] for c in gh["comment"].call_args_list]
        assert "pytest failed: 3 errors" in comment_bodies
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        mock_deploy.assert_not_called()
        assert mock_notify.called


class TestError:
    def test_failed_label_no_deploy(self, cfg, issue):
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("error", detail="claude exited 1: boom"),
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.notify"
        ) as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "failed"
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        mock_deploy.assert_not_called()
        assert mock_notify.called

    def test_does_not_attempt_any_git_diff_or_merge(self, cfg, issue):
        """Defense-in-depth: a non-'implemented' outcome must never even
        reach the denylist diff/merge git seam."""
        git = _GitRecorder()
        with _patch_github(issue), patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("error", detail="boom"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.notify"
        ):
            process_one(cfg)

        diff_or_merge_calls = [c for c in git.calls if c[0] != ["worktree", "prune"]]
        assert diff_or_merge_calls == []


# ---------------------------------------------------------------------------
# Bug 2 — a `gh` `CalledProcessError` while commenting/(re)labeling inside
# the failure/blocked reporting helpers must not crash `process_one`, and
# must not prevent the best-effort label swap to failed/blocked.
# ---------------------------------------------------------------------------


class TestGhResilientReporting:
    def test_failed_survives_comment_raising_called_process_error(self, cfg, issue):
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("gate_failed", detail="pytest failed"),
        ), patch("selfevolve.daemon.notify") as mock_notify:
            # First comment() call is the CLAIM (out of scope for this fix
            # and expected to keep working); the SECOND is the gate_failed
            # report inside `_failed`, which must not crash `process_one`.
            gh["comment"].side_effect = [
                None,
                subprocess.CalledProcessError(1, ["gh", "issue", "comment"]),
            ]
            outcome = process_one(cfg)  # must not raise

        assert outcome == "failed"
        gh["remove_label"].assert_any_call(cfg, issue.number, cfg.labels.building)
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called

    def test_blocked_survives_comment_raising_called_process_error(self, cfg, issue):
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("needs_clarification", question="מה?"),
        ), patch("selfevolve.daemon.notify") as mock_notify:
            gh["comment"].side_effect = [
                None,
                subprocess.CalledProcessError(1, ["gh", "issue", "comment"]),
            ]
            outcome = process_one(cfg)  # must not raise

        assert outcome == "blocked"
        gh["remove_label"].assert_any_call(cfg, issue.number, cfg.labels.building)
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.blocked)
        assert mock_notify.called

    def test_failed_survives_add_label_raising_called_process_error(self, cfg, issue):
        """Even if the label SWAP's `add_label` call itself raises, `_failed`
        must still return its status string — the swap is best-effort, and
        `remove_label` (the first half of the swap) must still have been
        attempted."""
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("error", detail="boom"),
        ), patch("selfevolve.daemon.notify") as mock_notify:
            # First add_label() call is the CLAIM (adds `building`); the
            # SECOND is the swap-to-`failed` inside `_swap_label`.
            gh["add_label"].side_effect = [
                None,
                subprocess.CalledProcessError(1, ["gh", "issue", "edit"]),
            ]
            outcome = process_one(cfg)  # must not raise

        assert outcome == "failed"
        gh["remove_label"].assert_any_call(cfg, issue.number, cfg.labels.building)
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called

    def test_rollback_and_report_survives_comment_raising_called_process_error(self, cfg, issue):
        git = _clean_git()
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch("selfevolve.daemon.ship.range_has_migration", return_value=False), patch(
            "selfevolve.daemon.ship.range_deleted_files", return_value=False
        ), patch("selfevolve.daemon.ship.deploy"), patch(
            "selfevolve.daemon.ship.smoke",
            return_value=SmokeResult(ok=False, checks={"app_root": "502"}),
        ), patch("selfevolve.daemon.ship.rollback"), patch(
            "selfevolve.daemon.limits.record_deploy"
        ), patch("selfevolve.daemon.notify") as mock_notify:
            # First comment() call is the CLAIM; the SECOND is the
            # rolled-back report inside `_rollback_and_report`.
            gh["comment"].side_effect = [
                None,
                subprocess.CalledProcessError(1, ["gh", "issue", "comment"]),
            ]
            outcome = process_one(cfg)  # must not raise

        assert outcome == "rolled_back"
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called


# ---------------------------------------------------------------------------
# Fix 2 / Fix 3 — fail-closed guards ahead of the denylist/merge gate
# (formerly `assert`s, which are stripped under PYTHONOPTIMIZE/`python -O`)
# ---------------------------------------------------------------------------


class TestEmptyHeadShaOrBranch:
    def test_implemented_with_empty_head_sha_fails_closed_no_deploy(self, cfg, issue):
        """Fix 2: `head_sha == ""` must fail closed rather than let
        `main..{head_sha}` degrade to `main..HEAD` in the denylist diff."""
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha=""),
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.ship.deployed_commit"
        ) as mock_deployed_commit, patch("selfevolve.daemon.notify") as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "failed"
        mock_deploy.assert_not_called()
        # must fail before even reaching the pre-deploy check.
        mock_deployed_commit.assert_not_called()
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called

    def test_implemented_with_empty_branch_fails_closed_no_deploy(self, cfg, issue):
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="", head_sha="abc123"),
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.notify"
        ) as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "failed"
        mock_deploy.assert_not_called()
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called


class TestUnexpectedOutcomeFailsClosed:
    def test_unknown_outcome_value_fails_closed_no_deploy(self, cfg, issue):
        """Fix 3: an `outcome` outside the known set (simulating what an
        `assert` would have let through under `python -O`) must resolve to
        `"failed"` via a real `if` guard — never reach the ship gate."""
        weird_result = _result(
            "mystery_outcome", branch="auto/issue-7", head_sha="abc123"
        )
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue", return_value=weird_result
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.ship.deployed_commit"
        ) as mock_deployed_commit, patch("selfevolve.daemon.notify") as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "failed"
        mock_deploy.assert_not_called()
        mock_deployed_commit.assert_not_called()
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called


# ---------------------------------------------------------------------------
# implemented + denylist violation — deploy must be UNREACHABLE
# ---------------------------------------------------------------------------


class TestImplementedDenylistViolation:
    def test_auth_py_violation_blocks_and_never_deploys(self, cfg, issue):
        git = _GitRecorder(diff_paths="backend/app/services/auth.py\nbackend/app/api/energy.py\n")
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deploy"
        ) as mock_deploy, patch(
            "selfevolve.daemon.ship.deployed_commit"
        ) as mock_deployed_commit, patch(
            "selfevolve.daemon.notify"
        ) as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "blocked"
        mock_deploy.assert_not_called()
        gh["close"].assert_not_called()
        # the gate must short-circuit BEFORE even asking what's live —
        # merge/deploy staging is provably unreached.
        mock_deployed_commit.assert_not_called()
        comment_bodies = [c.args[2] for c in gh["comment"].call_args_list]
        assert any("backend/app/services/auth.py" in body for body in comment_bodies)
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.blocked)
        assert mock_notify.called

    def test_changed_paths_diffs_with_no_renames_so_git_mv_cant_hide_denylisted_source(
        self, cfg, issue
    ):
        """Regression for the rename-detection denylist bypass: with rename
        detection ON (git's default), `git mv backend/app/services/auth.py
        backend/app/api_auth.py` shows up in `--name-only` output as ONLY
        the new path, so the denylisted OLD path never reaches
        `denylist_violations` and the gate wrongly passes. `_changed_paths`
        must invoke the git seam with `--no-renames` so a rename is reported
        as delete(old)+add(new) and the denylisted source path stays
        visible."""
        git = _GitRecorder(
            diff_paths="backend/app/services/auth.py\nbackend/app/api_auth.py\n"
        )
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deploy"
        ) as mock_deploy, patch("selfevolve.daemon.notify"):
            outcome = process_one(cfg)

        diff_calls = [c[0] for c in git.calls if c[0][0] == "diff"]
        assert len(diff_calls) == 1
        assert "--no-renames" in diff_calls[0]
        assert "--name-only" in diff_calls[0]
        assert outcome == "blocked"
        mock_deploy.assert_not_called()
        comment_bodies = [c.args[2] for c in gh["comment"].call_args_list]
        assert any("backend/app/services/auth.py" in body for body in comment_bodies)

    def test_migration_violation_blocks_and_never_deploys(self, cfg, issue):
        git = _GitRecorder(diff_paths="backend/migrations/versions/0007_add_col.py\n")
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deploy"
        ) as mock_deploy, patch("selfevolve.daemon.notify"):
            outcome = process_one(cfg)

        assert outcome == "blocked"
        mock_deploy.assert_not_called()
        gh["close"].assert_not_called()

    def test_never_attempts_merge_on_violation(self, cfg, issue):
        git = _GitRecorder(diff_paths="deploy/.env\n")
        with _patch_github(issue), patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deploy"
        ), patch("selfevolve.daemon.notify"):
            process_one(cfg)

        assert not any(c[0] == ["checkout", "main"] for c in git.calls)
        assert not any(c[0][:2] == ["merge", "--ff-only"] for c in git.calls)


class TestPreDeployCheckFailsClosed:
    def test_diff_seam_failure_resolves_to_failed_not_a_crash(self, cfg, issue):
        """A git-diff failure while computing the denylist gate must fail
        closed to a labeled `"failed"` outcome — never propagate out of
        `process_one`, and never reach `ship.deploy`."""

        def _broken_git(args, *, cwd):
            if args[:3] == ["diff", "--no-renames", "--name-only"]:
                return _proc(1, stderr="fatal: bad revision")
            if args == ["worktree", "prune"]:
                return _proc(0)
            raise AssertionError(f"unexpected git args: {args}")

        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=_broken_git), patch(
            "selfevolve.daemon.ship.deploy"
        ) as mock_deploy, patch("selfevolve.daemon.notify") as mock_notify:
            outcome = process_one(cfg)  # must not raise

        assert outcome == "failed"
        mock_deploy.assert_not_called()
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called

    def test_deployed_commit_failure_resolves_to_failed_not_a_crash(self, cfg, issue):
        git = _GitRecorder(diff_paths="backend/app/api/energy.py\n")
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", side_effect=DeployError("vps unreachable")
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.notify"
        ) as mock_notify:
            outcome = process_one(cfg)  # must not raise

        assert outcome == "failed"
        mock_deploy.assert_not_called()
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called


# ---------------------------------------------------------------------------
# implemented + clean diff + merge failure — deploy must be UNREACHABLE
# ---------------------------------------------------------------------------


class TestMergeFailure:
    def test_ff_only_merge_conflict_fails_no_deploy(self, cfg, issue):
        git = _GitRecorder(diff_paths="backend/app/api/energy.py\n", merge_ok=False)
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.notify"
        ) as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "failed"
        mock_deploy.assert_not_called()
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called

    def test_checkout_main_failure_fails_no_deploy(self, cfg, issue):
        git = _GitRecorder(diff_paths="backend/app/api/energy.py\n", checkout_ok=False)
        with _patch_github(issue), patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.notify"
        ):
            outcome = process_one(cfg)

        assert outcome == "failed"
        mock_deploy.assert_not_called()


# ---------------------------------------------------------------------------
# implemented + clean diff + merge ok — the actual ship path
# ---------------------------------------------------------------------------


def _clean_git(head_sha="abc123", merged_sha="mergedsha", base_branch="main") -> _GitRecorder:
    return _GitRecorder(
        diff_paths="backend/app/api/energy.py\n", rev_parse_sha=merged_sha, base_branch=base_branch
    )


class TestShipSuccess:
    def test_smoke_ok_deploys_closes_ships(self, cfg, issue):
        git = _clean_git()
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result(
                "implemented", branch="auto/issue-7", head_sha="abc123", summary="fixed the thing"
            ),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch("selfevolve.daemon.ship.range_has_migration", return_value=False), patch(
            "selfevolve.daemon.ship.range_deleted_files", return_value=False
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.ship.smoke",
            return_value=SmokeResult(ok=True, checks={"app_root": "200"}),
        ), patch("selfevolve.daemon.ship.rollback") as mock_rollback, patch(
            "selfevolve.daemon.limits.record_deploy"
        ) as mock_record_deploy, patch("selfevolve.daemon.notify") as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "shipped"
        mock_deploy.assert_called_once_with(cfg, "mergedsha", migrated=False, deleted_files=False)
        gh["close"].assert_called_once_with(cfg, issue.number)
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.shipped)
        mock_record_deploy.assert_called_once_with(cfg)
        mock_rollback.assert_not_called()
        comment_bodies = [c.args[2] for c in gh["comment"].call_args_list]
        assert any("mergedsha" in body and "fixed the thing" in body for body in comment_bodies)
        assert mock_notify.called

    def test_migration_and_deleted_files_flags_forwarded_from_range_helpers(self, cfg, issue):
        git = _clean_git()
        with _patch_github(issue), patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch("selfevolve.daemon.ship.range_has_migration", return_value=True), patch(
            "selfevolve.daemon.ship.range_deleted_files", return_value=True
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.ship.smoke", return_value=SmokeResult(ok=True, checks={})
        ), patch("selfevolve.daemon.limits.record_deploy"), patch("selfevolve.daemon.notify"):
            process_one(cfg)

        mock_deploy.assert_called_once_with(cfg, "mergedsha", migrated=True, deleted_files=True)


class TestMergeUsesVettedSha:
    def test_merge_invoked_with_head_sha_not_branch(self, cfg, issue):
        """Fix 1: the merge must operate on the VETTED `head_sha` (an
        immutable commit), never the mutable `branch` ref. Feed a result
        whose `branch` name differs from `head_sha` and assert the sha —
        not the branch name — is what actually reaches
        `git merge --ff-only`."""
        git = _GitRecorder(diff_paths="backend/app/api/energy.py\n", rev_parse_sha="mergedsha")
        with _patch_github(issue), patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result(
                "implemented", branch="auto/issue-7", head_sha="deadbeefvettedsha"
            ),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch("selfevolve.daemon.ship.range_has_migration", return_value=False), patch(
            "selfevolve.daemon.ship.range_deleted_files", return_value=False
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.ship.smoke", return_value=SmokeResult(ok=True, checks={})
        ), patch("selfevolve.daemon.limits.record_deploy"), patch("selfevolve.daemon.notify"):
            outcome = process_one(cfg)

        merge_calls = [c[0] for c in git.calls if c[0][:2] == ["merge", "--ff-only"]]
        assert merge_calls == [["merge", "--ff-only", "deadbeefvettedsha"]]
        assert outcome == "shipped"
        mock_deploy.assert_called_once_with(cfg, "mergedsha", migrated=False, deleted_files=False)

    def test_denylist_diff_also_uses_head_sha_not_branch(self, cfg, issue):
        """The denylist gate diffs `main..head_sha` too (pre-existing
        behavior) — confirm the vetted sha, not the branch name, drives
        that diff as well, so what's vetted and what's merged are
        provably the same commit."""
        git = _GitRecorder(diff_paths="backend/app/api/energy.py\n")
        with _patch_github(issue), patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result(
                "implemented", branch="auto/issue-7", head_sha="deadbeefvettedsha"
            ),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch("selfevolve.daemon.ship.range_has_migration", return_value=False), patch(
            "selfevolve.daemon.ship.range_deleted_files", return_value=False
        ), patch("selfevolve.daemon.ship.deploy"), patch(
            "selfevolve.daemon.ship.smoke", return_value=SmokeResult(ok=True, checks={})
        ), patch("selfevolve.daemon.limits.record_deploy"), patch("selfevolve.daemon.notify"):
            process_one(cfg)

        diff_calls = [
            c[0] for c in git.calls if c[0][:3] == ["diff", "--no-renames", "--name-only"]
        ]
        assert diff_calls == [
            ["diff", "--no-renames", "--name-only", "main..deadbeefvettedsha"]
        ]


class TestConfigurableBaseBranch:
    """`cfg.base_branch` (default `"main"`) is the base/deploy branch the
    daemon diffs against and merges into — for repos (like this one) whose
    real deploy branch isn't `main`, `SELF_EVOLVE_BASE_BRANCH` must redirect
    every one of those git operations, not just some of them."""

    def test_denylist_diff_and_merge_use_configured_base_branch_not_main(
        self, tmp_path, issue
    ):
        cfg = Config(repo_root=tmp_path, base_branch="pdm_v0.1")
        git = _clean_git(base_branch="pdm_v0.1")
        with _patch_github(issue), patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result(
                "implemented", branch="auto/issue-7", head_sha="deadbeefvettedsha"
            ),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch("selfevolve.daemon.ship.range_has_migration", return_value=False), patch(
            "selfevolve.daemon.ship.range_deleted_files", return_value=False
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.ship.smoke", return_value=SmokeResult(ok=True, checks={})
        ), patch("selfevolve.daemon.limits.record_deploy"), patch("selfevolve.daemon.notify"):
            outcome = process_one(cfg)

        diff_calls = [
            c[0] for c in git.calls if c[0][:3] == ["diff", "--no-renames", "--name-only"]
        ]
        assert diff_calls == [
            ["diff", "--no-renames", "--name-only", "pdm_v0.1..deadbeefvettedsha"]
        ]
        assert any(c[0] == ["checkout", "pdm_v0.1"] for c in git.calls)
        assert not any(c[0] == ["checkout", "main"] for c in git.calls)
        assert any(c[0] == ["rev-parse", "pdm_v0.1"] for c in git.calls)
        assert not any(c[0] == ["rev-parse", "main"] for c in git.calls)
        assert outcome == "shipped"
        assert mock_deploy.called


class TestShipSmokeFail:
    def test_smoke_fail_rolls_back_in_order_deploy_then_rollback(self, cfg, issue):
        git = _clean_git()
        call_order: list[str] = []
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch("selfevolve.daemon.ship.range_has_migration", return_value=False), patch(
            "selfevolve.daemon.ship.range_deleted_files", return_value=False
        ), patch(
            "selfevolve.daemon.ship.deploy", side_effect=lambda *a, **k: call_order.append("deploy")
        ) as mock_deploy, patch(
            "selfevolve.daemon.ship.smoke",
            return_value=SmokeResult(ok=False, checks={"app_root": "502"}),
        ), patch(
            "selfevolve.daemon.ship.rollback", side_effect=lambda *a, **k: call_order.append("rollback")
        ) as mock_rollback, patch("selfevolve.daemon.limits.record_deploy"), patch(
            "selfevolve.daemon.notify"
        ) as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "rolled_back"
        assert call_order == ["deploy", "rollback"]
        mock_deploy.assert_called_once()
        mock_rollback.assert_called_once_with(cfg, "prevsha")
        gh["close"].assert_not_called()
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        comment_bodies = [c.args[2] for c in gh["comment"].call_args_list]
        assert any("502" in body and "prevsha" in body for body in comment_bodies)
        assert mock_notify.called


class TestShipDeployError:
    def test_deploy_error_triggers_rollback_and_stays_loop_safe(self, cfg, issue):
        git = _clean_git()
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch("selfevolve.daemon.ship.range_has_migration", return_value=False), patch(
            "selfevolve.daemon.ship.range_deleted_files", return_value=False
        ), patch(
            "selfevolve.daemon.ship.deploy", side_effect=DeployError("backend rebuild failed")
        ), patch("selfevolve.daemon.ship.smoke") as mock_smoke, patch(
            "selfevolve.daemon.ship.rollback"
        ) as mock_rollback, patch("selfevolve.daemon.limits.record_deploy"), patch(
            "selfevolve.daemon.notify"
        ) as mock_notify:
            outcome = process_one(cfg)  # must not raise

        assert outcome == "rolled_back"
        mock_smoke.assert_not_called()
        mock_rollback.assert_called_once_with(cfg, "prevsha")
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called

    def test_deploy_error_and_rollback_also_fails_resolves_to_failed_no_crash(self, cfg, issue):
        git = _clean_git()
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch("selfevolve.daemon.ship.range_has_migration", return_value=False), patch(
            "selfevolve.daemon.ship.range_deleted_files", return_value=False
        ), patch(
            "selfevolve.daemon.ship.deploy", side_effect=DeployError("backend rebuild failed")
        ), patch(
            "selfevolve.daemon.ship.rollback", side_effect=DeployError("vps unreachable")
        ), patch("selfevolve.daemon.limits.record_deploy"), patch(
            "selfevolve.daemon.notify"
        ) as mock_notify:
            outcome = process_one(cfg)  # must not raise even though rollback ALSO fails

        assert outcome == "failed"
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called


# ---------------------------------------------------------------------------
# Fix 4 — a diff-error BEFORE anything deployed must fail closed WITHOUT a
# spurious rollback (nothing was ever deployed, so there is nothing to undo).
# ---------------------------------------------------------------------------


class TestPreDeployDiffFailsClosedNoRollback:
    def test_range_has_migration_raising_deployerror_no_rollback_no_deploy(self, cfg, issue):
        git = _clean_git()
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch(
            "selfevolve.daemon.ship.range_has_migration",
            side_effect=DeployError("git diff failed"),
        ), patch("selfevolve.daemon.ship.range_deleted_files"), patch(
            "selfevolve.daemon.ship.deploy"
        ) as mock_deploy, patch("selfevolve.daemon.ship.rollback") as mock_rollback, patch(
            "selfevolve.daemon.limits.record_deploy"
        ) as mock_record_deploy, patch("selfevolve.daemon.notify") as mock_notify:
            outcome = process_one(cfg)  # must not raise, must not touch production

        assert outcome == "failed"
        mock_deploy.assert_not_called()
        mock_rollback.assert_not_called()
        mock_record_deploy.assert_not_called()
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called

    def test_range_deleted_files_raising_deployerror_no_rollback_no_deploy(self, cfg, issue):
        git = _clean_git()
        with _patch_github(issue) as gh, patch(
            "selfevolve.daemon.harness.run_issue",
            return_value=_result("implemented", branch="auto/issue-7", head_sha="abc123"),
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch(
            "selfevolve.daemon.ship.deployed_commit", return_value="prevsha"
        ), patch(
            "selfevolve.daemon.ship.range_has_migration", return_value=False
        ), patch(
            "selfevolve.daemon.ship.range_deleted_files",
            side_effect=DeployError("git diff failed"),
        ), patch("selfevolve.daemon.ship.deploy") as mock_deploy, patch(
            "selfevolve.daemon.ship.rollback"
        ) as mock_rollback, patch("selfevolve.daemon.limits.record_deploy") as mock_record_deploy, patch(
            "selfevolve.daemon.notify"
        ) as mock_notify:
            outcome = process_one(cfg)

        assert outcome == "failed"
        mock_deploy.assert_not_called()
        mock_rollback.assert_not_called()
        mock_record_deploy.assert_not_called()
        gh["add_label"].assert_any_call(cfg, issue.number, cfg.labels.failed)
        assert mock_notify.called


# ---------------------------------------------------------------------------
# worktree cleanup — always attempted, on every path
# ---------------------------------------------------------------------------


class TestWorktreeCleanup:
    @pytest.mark.parametrize(
        "result",
        [
            _result("needs_clarification", question="?"),
            _result("gate_failed", detail="red"),
            _result("error", detail="boom"),
        ],
    )
    def test_prune_called_on_every_non_implemented_outcome(self, cfg, issue, result):
        git = _GitRecorder()
        with _patch_github(issue), patch(
            "selfevolve.daemon.harness.run_issue", return_value=result
        ), patch("selfevolve.daemon._run_git", side_effect=git), patch("selfevolve.daemon.notify"):
            process_one(cfg)

        assert any(c[0] == ["worktree", "prune"] for c in git.calls)


# ---------------------------------------------------------------------------
# Fix 5 — single-instance process lock (TOCTOU backstop for the issue claim)
# ---------------------------------------------------------------------------


class TestLock:
    def test_acquire_lock_succeeds_and_creates_lock_file(self, cfg):
        fh = daemon_module._acquire_lock(cfg)
        try:
            assert fh is not None
            assert daemon_module._lock_path(cfg).exists()
        finally:
            if fh is not None:
                fh.close()

    def test_second_acquire_while_first_held_returns_none(self, cfg):
        """The core TOCTOU backstop: a second process (or a second call in
        this one) must NOT be able to acquire the lock while the first
        holder is still alive."""
        first = daemon_module._acquire_lock(cfg)
        assert first is not None
        try:
            second = daemon_module._acquire_lock(cfg)
            assert second is None
        finally:
            first.close()

    def test_lock_acquirable_again_after_release(self, cfg):
        first = daemon_module._acquire_lock(cfg)
        assert first is not None
        first.close()

        second = daemon_module._acquire_lock(cfg)
        try:
            assert second is not None
        finally:
            if second is not None:
                second.close()


class TestMainRefusesSecondInstance:
    def test_main_returns_without_looping_when_lock_already_held(self, cfg):
        with patch("selfevolve.daemon._acquire_lock", return_value=None), patch(
            "selfevolve.daemon.process_one"
        ) as mock_process_one, patch("selfevolve.daemon.notify") as mock_notify, patch(
            "selfevolve.daemon.time.sleep"
        ) as mock_sleep, patch("selfevolve.daemon.limits.is_paused") as mock_is_paused:
            daemon_module.main(cfg)

        # must never even enter the loop — no process_one, no sleep, no
        # limits check — just log + notify + return.
        mock_process_one.assert_not_called()
        mock_sleep.assert_not_called()
        mock_is_paused.assert_not_called()
        assert mock_notify.called

    def test_main_runs_loop_normally_when_lock_free(self, cfg):
        """Sanity check: with the real (unmocked) `_acquire_lock`, `main`
        still runs its loop when no other instance holds the lock."""
        with patch("selfevolve.daemon.limits.is_paused", return_value=False), patch(
            "selfevolve.daemon.limits.over_rate", return_value=False
        ), patch(
            "selfevolve.daemon.process_one", return_value="idle"
        ) as mock_process_one, patch(
            "selfevolve.daemon.time.sleep", side_effect=_stop_after(1)
        ):
            daemon_module.main(cfg)

        mock_process_one.assert_called_once_with(cfg)


# ---------------------------------------------------------------------------
# main() — the loop: pause / rate-cap backoff, crash safety
# ---------------------------------------------------------------------------


def _stop_after(n: int):
    state = {"count": 0}

    def _side_effect(*args, **kwargs):
        state["count"] += 1
        if state["count"] >= n:
            daemon_module._stop_requested = True

    return _side_effect


class TestMainLoop:
    def test_paused_backs_off_without_calling_process_one(self, cfg):
        with patch("selfevolve.daemon.limits.is_paused", return_value=True), patch(
            "selfevolve.daemon.limits.over_rate", return_value=False
        ), patch("selfevolve.daemon.process_one") as mock_process_one, patch(
            "selfevolve.daemon.time.sleep", side_effect=_stop_after(1)
        ) as mock_sleep:
            daemon_module.main(cfg)

        mock_process_one.assert_not_called()
        mock_sleep.assert_called_with(cfg.poll_seconds)

    def test_over_rate_backs_off_without_calling_process_one(self, cfg):
        with patch("selfevolve.daemon.limits.is_paused", return_value=False), patch(
            "selfevolve.daemon.limits.over_rate", return_value=True
        ), patch("selfevolve.daemon.process_one") as mock_process_one, patch(
            "selfevolve.daemon.time.sleep", side_effect=_stop_after(1)
        ):
            daemon_module.main(cfg)

        mock_process_one.assert_not_called()

    def test_normal_tick_calls_process_one_once(self, cfg):
        with patch("selfevolve.daemon.limits.is_paused", return_value=False), patch(
            "selfevolve.daemon.limits.over_rate", return_value=False
        ), patch("selfevolve.daemon.process_one", return_value="idle") as mock_process_one, patch(
            "selfevolve.daemon.time.sleep", side_effect=_stop_after(1)
        ):
            daemon_module.main(cfg)

        mock_process_one.assert_called_once_with(cfg)

    def test_process_one_exception_is_swallowed_loop_survives(self, cfg):
        with patch("selfevolve.daemon.limits.is_paused", return_value=False), patch(
            "selfevolve.daemon.limits.over_rate", return_value=False
        ), patch(
            "selfevolve.daemon.process_one", side_effect=RuntimeError("kaboom")
        ), patch("selfevolve.daemon.notify") as mock_notify, patch(
            "selfevolve.daemon.time.sleep", side_effect=_stop_after(1)
        ):
            daemon_module.main(cfg)  # must not raise

        assert mock_notify.called

    def test_notify_also_raising_does_not_crash_the_loop(self, cfg):
        """Even a `notify` implementation bug during error-reporting must
        not escape `main` — the loop-safety guarantee is layered."""
        with patch("selfevolve.daemon.limits.is_paused", return_value=False), patch(
            "selfevolve.daemon.limits.over_rate", return_value=False
        ), patch(
            "selfevolve.daemon.process_one", side_effect=RuntimeError("kaboom")
        ), patch(
            "selfevolve.daemon.notify", side_effect=RuntimeError("notify also broken")
        ), patch("selfevolve.daemon.time.sleep", side_effect=_stop_after(1)):
            daemon_module.main(cfg)  # must not raise


class TestEntrypoint:
    """Task 6: `python -m selfevolve.daemon` must run `main(load_config())`.

    This inspects the module's source for the `if __name__ == "__main__":`
    guard rather than executing it — actually running the guard would start
    the real persistent loop against the real repo, which is explicitly out
    of scope here (the real end-to-end run is a separate human-gated step;
    see the module docstring on single-instance/cwd requirements).
    """

    def test_module_has_dunder_main_guard_calling_main_of_load_config(self):
        import inspect

        source = inspect.getsource(daemon_module)
        assert 'if __name__ == "__main__":' in source
        guard_body = source.split('if __name__ == "__main__":', 1)[1]
        # the guard body must call main(load_config()) — not e.g. be left as
        # a stub, or call some other/no entry point.
        assert "main(load_config())" in guard_body

    def test_load_config_is_importable_from_the_daemon_module(self):
        assert callable(daemon_module.load_config)
        assert callable(daemon_module.main)

    def test_selfevolve_daemon_is_a_resolvable_module_path_for_dash_m(self):
        import importlib.util

        spec = importlib.util.find_spec("selfevolve.daemon")
        assert spec is not None
