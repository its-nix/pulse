"""Tests for selfevolve.harness — the per-issue headless-Claude-Code harness.

Every test patches `selfevolve.harness._run_git` and/or
`selfevolve.harness._run_claude` — the two subprocess seams this module
funnels every git-worktree command and every headless `claude` invocation
through — so the real `claude` binary is NEVER launched and the real repo's
worktrees are NEVER touched. (A REAL Claude Code run is exercised only in
Task 6's guarded dry-run.)
"""

from __future__ import annotations

import json
import subprocess
from unittest.mock import patch

import pytest

from selfevolve.config import DEFAULT_DENYLIST, Config
from selfevolve.github import Issue
from selfevolve.harness import (
    CLAUDE_TIMEOUT_SECONDS,
    HarnessResult,
    _build_claude_argv,
    run_issue,
)
from selfevolve.prompts import HARNESS_SYSTEM, build_harness_prompt


@pytest.fixture
def cfg(tmp_path) -> Config:
    return Config(repo_root=tmp_path)


@pytest.fixture
def issue() -> Issue:
    return Issue(
        number=42,
        title="Add a widget counter",
        body="Acceptance criteria:\n- shows a live count\n- resets nightly",
        labels=["auto"],
        created_at="2026-07-10T00:00:00Z",
    )


def _proc(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


def _envelope(final_text: str) -> str:
    return json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": final_text})


def _outcome_text(outcome: str, summary: str = "did the thing", question: str | None = None) -> str:
    payload = {"outcome": outcome, "summary": summary, "question": question}
    return f"Some narration first.\n{json.dumps(payload)}"


class _GitRecorder:
    """Records every `_run_git(args, cwd=...)` call and answers `rev-parse
    HEAD` with successive shas from `head_shas`, so tests can simulate
    "no commits made" (same sha twice) vs "commits made" (sha advances)."""

    def __init__(
        self,
        head_shas: list[str],
        *,
        add_ok: bool = True,
        remove_ok: bool = True,
        branch_delete_ok: bool = True,
    ):
        self.head_shas = list(head_shas)
        self.add_ok = add_ok
        self.remove_ok = remove_ok
        self.branch_delete_ok = branch_delete_ok
        self.calls: list[tuple[list[str], object]] = []

    def __call__(self, args: list[str], *, cwd) -> subprocess.CompletedProcess:
        self.calls.append((args, cwd))
        if args[:2] == ["worktree", "add"]:
            return _proc(0 if self.add_ok else 1, stderr="" if self.add_ok else "add failed")
        if args[:2] == ["worktree", "remove"]:
            return _proc(0 if self.remove_ok else 1, stderr="" if self.remove_ok else "remove failed")
        if args[:2] == ["branch", "-D"]:
            return _proc(
                0 if self.branch_delete_ok else 1,
                stderr="" if self.branch_delete_ok else "branch not found",
            )
        if args == ["rev-parse", "HEAD"]:
            sha = self.head_shas.pop(0) if self.head_shas else "deadbeef"
            return _proc(0, stdout=f"{sha}\n")
        raise AssertionError(f"unexpected git args: {args}")


# ---------------------------------------------------------------------------
# prompts.py
# ---------------------------------------------------------------------------


class TestBuildHarnessPrompt:
    def test_includes_issue_number_title_and_body(self, issue):
        prompt = build_harness_prompt(issue)
        assert "#42" in prompt
        assert issue.title in prompt
        assert issue.body in prompt

    def test_includes_do_not_deploy_contract(self, issue):
        prompt = build_harness_prompt(issue)
        assert "do not deploy" in prompt.lower() or "do not deploy" in prompt or "not deploy" in prompt.lower()
        assert "not push to main" in prompt.lower() or "do not push to main" in prompt.lower()
        assert "vps" in prompt.lower()

    def test_includes_json_final_message_contract(self, issue):
        prompt = build_harness_prompt(issue)
        assert '"outcome"' in prompt
        assert "needs_clarification" in prompt


class TestHarnessSystem:
    def test_forbids_deploy_push_main_and_vps(self):
        text = HARNESS_SYSTEM.lower()
        assert "deploy" in text
        assert "push" in text and "main" in text
        assert "vps" in text

    def test_references_denylisted_paths(self):
        for pattern in DEFAULT_DENYLIST:
            assert pattern in HARNESS_SYSTEM

    def test_has_json_final_message_contract(self):
        assert '"outcome"' in HARNESS_SYSTEM
        assert "needs_clarification" in HARNESS_SYSTEM
        assert "hebrew" in HARNESS_SYSTEM.lower()

    def test_confines_work_to_the_worktree(self):
        assert "worktree" in HARNESS_SYSTEM.lower()


# ---------------------------------------------------------------------------
# _build_claude_argv
# ---------------------------------------------------------------------------


class TestBuildClaudeArgv:
    def test_emits_verified_flags_and_prompt_and_system(self):
        argv = _build_claude_argv("my prompt", "my system")
        assert argv == [
            "claude",
            "-p",
            "my prompt",
            "--output-format",
            "json",
            "--append-system-prompt",
            "my system",
            "--permission-mode",
            "bypassPermissions",
        ]


# ---------------------------------------------------------------------------
# run_issue — worktree lifecycle
# ---------------------------------------------------------------------------


class TestWorktreeLifecycle:
    def test_creates_worktree_on_auto_issue_branch(self, cfg, issue):
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        claude_proc = _proc(0, stdout=_envelope(_outcome_text("gate_failed")))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            run_issue(cfg, issue)

        add_calls = [c for c in git.calls if c[0][:2] == ["worktree", "add"]]
        assert len(add_calls) == 1
        add_args, add_cwd = add_calls[0]
        assert add_args[3] == "auto/issue-42"
        assert add_args[-1] == "main"
        assert str(cfg.repo_root / "self-evolve" / ".work" / "issue-42") in add_args
        assert add_cwd == cfg.repo_root

    def test_worktree_add_branches_off_configured_base_branch(self, tmp_path, issue):
        cfg = Config(repo_root=tmp_path, base_branch="pdm_v0.1")
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        claude_proc = _proc(0, stdout=_envelope(_outcome_text("gate_failed")))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            run_issue(cfg, issue)

        add_calls = [c for c in git.calls if c[0][:2] == ["worktree", "add"]]
        assert len(add_calls) == 1
        add_args, _ = add_calls[0]
        assert add_args[-1] == "pdm_v0.1"

    def test_removes_worktree_in_finally_on_success(self, cfg, issue):
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        claude_proc = _proc(0, stdout=_envelope(_outcome_text("implemented")))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            run_issue(cfg, issue)

        remove_calls = [c for c in git.calls if c[0][:2] == ["worktree", "remove"]]
        assert len(remove_calls) == 1
        assert str(cfg.repo_root / "self-evolve" / ".work" / "issue-42") in remove_calls[0][0]

    def test_removes_worktree_in_finally_even_when_run_errors(self, cfg, issue):
        git = _GitRecorder(head_shas=["sha1"])
        claude_proc = _proc(1, stdout="", stderr="boom")

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "error"
        remove_calls = [c for c in git.calls if c[0][:2] == ["worktree", "remove"]]
        assert len(remove_calls) == 1

    def test_removes_worktree_in_finally_even_when_claude_times_out(self, cfg, issue):
        git = _GitRecorder(head_shas=["sha1"])

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude",
            side_effect=subprocess.TimeoutExpired(cmd=["claude"], timeout=CLAUDE_TIMEOUT_SECONDS),
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "error"
        remove_calls = [c for c in git.calls if c[0][:2] == ["worktree", "remove"]]
        assert len(remove_calls) == 1


# ---------------------------------------------------------------------------
# run_issue — outcome mapping
# ---------------------------------------------------------------------------


class TestOutcomeMapping:
    @pytest.mark.parametrize(
        "outcome",
        ["implemented", "gate_failed", "needs_clarification", "error"],
    )
    def test_maps_mocked_outcome_json_verbatim(self, cfg, issue, outcome):
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        question = "מה בדיוק אתה רוצה?" if outcome == "needs_clarification" else None
        claude_proc = _proc(
            0, stdout=_envelope(_outcome_text(outcome, summary="a summary", question=question))
        )

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert isinstance(result, HarnessResult)
        assert result.outcome == outcome
        assert result.summary == "a summary"
        if outcome == "needs_clarification":
            assert result.question == question
        else:
            assert result.question is None

    def test_commits_made_sets_branch_and_head_sha(self, cfg, issue):
        git = _GitRecorder(head_shas=["base_sha", "new_sha_after_commits"])
        claude_proc = _proc(0, stdout=_envelope(_outcome_text("implemented")))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "implemented"
        assert result.branch == "auto/issue-42"
        assert result.head_sha == "new_sha_after_commits"

    def test_no_commits_leaves_branch_and_head_sha_none(self, cfg, issue):
        git = _GitRecorder(head_shas=["same_sha", "same_sha"])
        claude_proc = _proc(0, stdout=_envelope(_outcome_text("gate_failed")))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.branch is None
        assert result.head_sha is None


# ---------------------------------------------------------------------------
# run_issue — defensive error paths
# ---------------------------------------------------------------------------


class TestErrorPaths:
    def test_nonzero_claude_exit_is_error(self, cfg, issue):
        git = _GitRecorder(head_shas=["sha1"])
        claude_proc = _proc(1, stdout="", stderr="crashed")

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "error"
        assert result.branch is None
        assert result.head_sha is None
        assert "crashed" in result.detail

    def test_timeout_is_error(self, cfg, issue):
        git = _GitRecorder(head_shas=["sha1"])

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude",
            side_effect=subprocess.TimeoutExpired(cmd=["claude"], timeout=CLAUDE_TIMEOUT_SECONDS),
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "error"
        assert "timeout" in result.detail.lower()

    def test_non_json_envelope_is_error(self, cfg, issue):
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        claude_proc = _proc(0, stdout="not json at all")

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "error"
        assert "not json at all" in result.detail

    def test_missing_outcome_json_is_error(self, cfg, issue):
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        claude_proc = _proc(0, stdout=_envelope("I did some stuff but forgot the JSON line."))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "error"
        assert "forgot the JSON line" in result.detail

    def test_worktree_add_failure_is_error(self, cfg, issue):
        git = _GitRecorder(head_shas=[], add_ok=False)

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude"
        ) as mock_claude:
            result = run_issue(cfg, issue)

        assert result.outcome == "error"
        mock_claude.assert_not_called()

    def test_missing_claude_binary_is_error(self, cfg, issue):
        """`FileNotFoundError` (claude not on PATH) must be caught and
        fail-closed to outcome="error" — never propagate out of run_issue,
        and never leave behind a branch/head_sha."""
        git = _GitRecorder(head_shas=["sha1"])

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude",
            side_effect=FileNotFoundError("claude: not found"),
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "error"
        assert result.branch is None
        assert result.head_sha is None
        assert "claude" in result.detail.lower()

    def test_generic_exception_during_invocation_is_error(self, cfg, issue):
        """Any other exception raised while invoking/parsing the claude
        seam (OSError, a bug in our own parsing, etc.) must also fail
        closed to outcome="error", not propagate."""
        git = _GitRecorder(head_shas=["sha1"])

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude",
            side_effect=RuntimeError("unexpected boom"),
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "error"
        assert result.branch is None
        assert result.head_sha is None
        assert "boom" in result.detail


# ---------------------------------------------------------------------------
# run_issue — strict, fail-closed outcome JSON extraction
# ---------------------------------------------------------------------------


class TestStrictOutcomeParsing:
    def test_embedded_example_in_prose_does_not_override_final_standalone_line(
        self, cfg, issue
    ):
        """An EXAMPLE `{"outcome": "implemented"}` embedded mid-sentence in
        the narration must NOT be picked up — only the real final standalone
        JSON line (here, gate_failed) counts."""
        final_text = (
            "I was unable to finish the task; a successful run would have ended "
            'with something like {"outcome": "implemented", "summary": "ok", '
            '"question": null} but that is not what happened here.\n'
            + json.dumps(
                {"outcome": "gate_failed", "summary": "gates red", "question": None}
            )
        )
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        claude_proc = _proc(0, stdout=_envelope(final_text))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "gate_failed"
        assert result.outcome != "implemented"
        assert result.branch is None
        assert result.head_sha is None

    def test_embedded_example_with_no_standalone_final_line_is_error(self, cfg, issue):
        """An embedded `{"outcome": "implemented"}` inside a prose sentence,
        with NO standalone final JSON line anywhere, must fail closed to
        error — never implemented."""
        final_text = (
            "I failed to implement this. Note that a success report would "
            'look like {"outcome": "implemented", "summary": "ok", '
            '"question": null} in general terms.'
        )
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        claude_proc = _proc(0, stdout=_envelope(final_text))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "error"
        assert result.branch is None
        assert result.head_sha is None

    def test_garbage_final_text_is_error(self, cfg, issue):
        final_text = "??? not json {{{ broken nonsense )))"
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        claude_proc = _proc(0, stdout=_envelope(final_text))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "error"

    def test_clean_successful_run_is_implemented_with_branch_and_head_sha(
        self, cfg, issue
    ):
        final_text = (
            "Implemented the widget counter and ran all gates green.\n"
            + json.dumps(
                {
                    "outcome": "implemented",
                    "summary": "added the widget counter",
                    "question": None,
                }
            )
        )
        git = _GitRecorder(head_shas=["base_sha", "commit_sha"])
        claude_proc = _proc(0, stdout=_envelope(final_text))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "implemented"
        assert result.branch == "auto/issue-42"
        assert result.head_sha == "commit_sha"

    def test_gate_failed_with_commit_hides_branch_and_head_sha(self, cfg, issue):
        """Fix 4: even if a commit landed, a non-'implemented' outcome must
        NEVER expose branch/head_sha — a daemon must not be able to ship a
        known-failed run by keying off branch presence."""
        final_text = json.dumps(
            {"outcome": "gate_failed", "summary": "gates red", "question": None}
        )
        git = _GitRecorder(head_shas=["base_sha", "commit_sha_that_exists"])
        claude_proc = _proc(0, stdout=_envelope(final_text))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "gate_failed"
        assert result.branch is None
        assert result.head_sha is None
        assert "commit_sha_that_exists" in result.detail


# ---------------------------------------------------------------------------
# run_issue — Bug 1: non-implemented outcomes must never lose the failure
# reason when Claude's own outcome JSON omits the field the daemon surfaces
# (`detail` for gate_failed/error, `question` for needs_clarification) —
# fall back to the truncated final assistant text instead of an empty string.
# ---------------------------------------------------------------------------


class TestDetailFallback:
    @pytest.mark.parametrize("outcome", ["gate_failed", "error"])
    def test_missing_detail_falls_back_to_truncated_final_text(self, cfg, issue, outcome):
        final_text = (
            "I could not get the gates green because of a flaky network call "
            "in the frontend test suite that I was unable to resolve.\n"
            + json.dumps({"outcome": outcome, "summary": "gates red"})
        )
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        claude_proc = _proc(0, stdout=_envelope(final_text))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == outcome
        assert result.detail  # non-empty
        assert "flaky network call" in result.detail

    def test_missing_question_falls_back_to_truncated_final_text(self, cfg, issue):
        final_text = (
            "The issue does not specify which endpoint to add the field to, "
            "so I stopped without making changes.\n"
            + json.dumps({"outcome": "needs_clarification", "summary": "ambiguous"})
        )
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        claude_proc = _proc(0, stdout=_envelope(final_text))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "needs_clarification"
        assert result.question
        assert "does not specify which endpoint" in result.question

    def test_present_detail_reason_is_not_overwritten_by_fallback(self, cfg, issue):
        """When a commit DID land (harness already synthesizes a non-empty
        detail explaining why branch/head_sha are hidden), the fallback must
        not clobber that — it only kicks in when the surfaced field would
        otherwise be empty."""
        final_text = json.dumps({"outcome": "gate_failed", "summary": "gates red"})
        git = _GitRecorder(head_shas=["base_sha", "commit_sha_present"])
        claude_proc = _proc(0, stdout=_envelope(final_text))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert "commit_sha_present" in result.detail
        assert final_text not in result.detail

    def test_implemented_outcome_detail_is_still_always_empty(self, cfg, issue):
        """The fallback is scoped to non-'implemented' outcomes only — must
        not alter the 'implemented' path's detail contract."""
        final_text = json.dumps({"outcome": "implemented", "summary": "did it"})
        git = _GitRecorder(head_shas=["base_sha", "commit_sha"])
        claude_proc = _proc(0, stdout=_envelope(final_text))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "implemented"
        assert result.detail == ""


# ---------------------------------------------------------------------------
# run_issue — Bug 3: the disposable `auto/issue-N` branch must not linger
# after the worktree is removed.
# ---------------------------------------------------------------------------


class TestBranchCleanup:
    def test_deletes_auto_branch_after_worktree_removal(self, cfg, issue):
        git = _GitRecorder(head_shas=["sha1", "sha1"])
        claude_proc = _proc(0, stdout=_envelope(_outcome_text("gate_failed")))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            run_issue(cfg, issue)

        branch_delete_calls = [c for c in git.calls if c[0][:2] == ["branch", "-D"]]
        assert len(branch_delete_calls) == 1
        args, cwd = branch_delete_calls[0]
        assert args == ["branch", "-D", "auto/issue-42"]
        assert cwd == cfg.repo_root

        remove_idx = next(
            i for i, c in enumerate(git.calls) if c[0][:2] == ["worktree", "remove"]
        )
        delete_idx = git.calls.index(branch_delete_calls[0])
        assert delete_idx > remove_idx

    def test_deletes_branch_even_on_implemented_outcome(self, cfg, issue):
        """The branch is disposable regardless of outcome: the daemon merges
        the immutable `head_sha` commit object, never this branch ref (see
        `selfevolve.daemon._merge_to_main`), so deleting it post-run is safe
        even when the run succeeded."""
        git = _GitRecorder(head_shas=["base_sha", "commit_sha"])
        claude_proc = _proc(0, stdout=_envelope(_outcome_text("implemented")))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "implemented"
        assert result.head_sha == "commit_sha"
        branch_delete_calls = [c for c in git.calls if c[0][:2] == ["branch", "-D"]]
        assert branch_delete_calls == [(["branch", "-D", "auto/issue-42"], cfg.repo_root)]

    def test_tolerates_branch_already_gone(self, cfg, issue):
        """A nonzero exit from `git branch -D` (branch already deleted/never
        created) must not raise — `_run_git` never raises on nonzero exit,
        and `run_issue` must not add any check that would change that."""
        git = _GitRecorder(head_shas=["sha1", "sha1"], branch_delete_ok=False)
        claude_proc = _proc(0, stdout=_envelope(_outcome_text("gate_failed")))

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude", return_value=claude_proc
        ):
            result = run_issue(cfg, issue)  # must not raise

        assert result.outcome == "gate_failed"
        branch_delete_calls = [c for c in git.calls if c[0][:2] == ["branch", "-D"]]
        assert len(branch_delete_calls) == 1

    def test_deletes_branch_even_when_claude_invocation_errors(self, cfg, issue):
        """The `finally` runs regardless of which error path was taken —
        confirm branch cleanup happens even on a claude-seam exception."""
        git = _GitRecorder(head_shas=["sha1"])

        with patch("selfevolve.harness._run_git", side_effect=git), patch(
            "selfevolve.harness._run_claude",
            side_effect=RuntimeError("boom"),
        ):
            result = run_issue(cfg, issue)

        assert result.outcome == "error"
        branch_delete_calls = [c for c in git.calls if c[0][:2] == ["branch", "-D"]]
        assert branch_delete_calls == [(["branch", "-D", "auto/issue-42"], cfg.repo_root)]


class TestProvisionWorktreeDeps:
    """`_provision_worktree_deps` symlinks the main checkout's untracked dep
    dirs (node_modules, .venv) into a fresh worktree so the gates can run."""

    def test_symlinks_existing_dep_dirs_into_worktree(self, tmp_path):
        from selfevolve.harness import _provision_worktree_deps

        repo_root = tmp_path / "repo"
        (repo_root / "frontend" / "node_modules").mkdir(parents=True)
        (repo_root / "backend" / ".venv").mkdir(parents=True)
        (repo_root / "frontend" / "node_modules" / "marker").write_text("x")

        worktree = tmp_path / "wt"
        (worktree / "frontend").mkdir(parents=True)
        (worktree / "backend").mkdir(parents=True)

        cfg = Config(repo_root=repo_root)
        _provision_worktree_deps(cfg, worktree)

        nm = worktree / "frontend" / "node_modules"
        venv = worktree / "backend" / ".venv"
        assert nm.is_symlink() and (nm / "marker").read_text() == "x"
        assert venv.is_symlink()
        assert nm.resolve() == (repo_root / "frontend" / "node_modules").resolve()

    def test_best_effort_when_source_missing(self, tmp_path):
        from selfevolve.harness import _provision_worktree_deps

        repo_root = tmp_path / "repo"
        repo_root.mkdir()
        worktree = tmp_path / "wt"
        (worktree / "frontend").mkdir(parents=True)

        cfg = Config(repo_root=repo_root)
        # No source dep dirs exist — must not raise, must not create links.
        _provision_worktree_deps(cfg, worktree)
        assert not (worktree / "frontend" / "node_modules").exists()

    def test_does_not_clobber_existing_dir(self, tmp_path):
        from selfevolve.harness import _provision_worktree_deps

        repo_root = tmp_path / "repo"
        (repo_root / "frontend" / "node_modules").mkdir(parents=True)
        worktree = tmp_path / "wt"
        existing = worktree / "frontend" / "node_modules"
        existing.mkdir(parents=True)
        (existing / "already").write_text("keep")

        cfg = Config(repo_root=repo_root)
        _provision_worktree_deps(cfg, worktree)
        # Pre-existing real dir is left untouched (not replaced by a symlink).
        assert not existing.is_symlink()
        assert (existing / "already").read_text() == "keep"
