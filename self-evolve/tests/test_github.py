"""Tests for selfevolve.github — a thin wrapper over the `gh` GitHub CLI.

Every test patches ``selfevolve.github._run_gh`` — the single seam through
which all `gh` invocations flow — so no real `gh` binary or network access is
exercised.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from selfevolve.config import Config, Labels
from selfevolve.github import (
    Issue,
    add_label,
    close,
    comment,
    list_open_auto_issues,
    remove_label,
    select_next,
)


@pytest.fixture
def cfg(tmp_path) -> Config:
    return Config(repo_root=tmp_path)


def _gh_issue(number, title="title", body="body", labels=None, created_at="2024-01-01T00:00:00Z"):
    """Build one element of `gh issue list --json ...`'s JSON array."""
    return {
        "number": number,
        "title": title,
        "body": body,
        "labels": [{"id": f"L{i}", "name": name} for i, name in enumerate(labels or [])],
        "createdAt": created_at,
    }


class TestListOpenAutoIssues:
    def test_parses_gh_json_into_issues(self, cfg):
        raw = [
            _gh_issue(1, title="First", body="Body one", labels=["auto"], created_at="2024-01-01T00:00:00Z"),
            _gh_issue(
                2,
                title="Second",
                body="Body two",
                labels=["auto", "hold"],
                created_at="2024-02-01T00:00:00Z",
            ),
        ]
        with patch("selfevolve.github._run_gh", return_value=json.dumps(raw)) as mock_run:
            issues = list_open_auto_issues(cfg)

        assert issues == [
            Issue(number=1, title="First", body="Body one", labels=["auto"], created_at="2024-01-01T00:00:00Z"),
            Issue(
                number=2,
                title="Second",
                body="Body two",
                labels=["auto", "hold"],
                created_at="2024-02-01T00:00:00Z",
            ),
        ]
        mock_run.assert_called_once_with(
            [
                "issue",
                "list",
                "--label",
                "auto",
                "--state",
                "open",
                "--json",
                "number,title,body,labels,createdAt",
            ]
        )

    def test_empty_list_returns_empty(self, cfg):
        with patch("selfevolve.github._run_gh", return_value="[]"):
            issues = list_open_auto_issues(cfg)
        assert issues == []

    def test_uses_configured_auto_label_not_a_hardcoded_literal(self):
        cfg = Config(repo_root=Path("/tmp/does-not-matter"), labels=Labels(auto="needs-triage"))
        with patch("selfevolve.github._run_gh", return_value="[]") as mock_run:
            list_open_auto_issues(cfg)
        args = mock_run.call_args[0][0]
        assert args[: args.index("--state")] == ["issue", "list", "--label", "needs-triage"]


class TestSelectNext:
    def test_picks_the_oldest(self, cfg):
        older = Issue(1, "old", "b", ["auto"], "2024-01-01T00:00:00Z")
        newer = Issue(2, "new", "b", ["auto"], "2024-06-01T00:00:00Z")
        assert select_next([newer, older], cfg) == older

    def test_skips_hold_blocked_building_failed(self, cfg):
        hold = Issue(1, "h", "b", ["auto", "hold"], "2024-01-01T00:00:00Z")
        blocked = Issue(2, "bl", "b", ["auto", "blocked"], "2024-01-02T00:00:00Z")
        building = Issue(3, "bu", "b", ["auto", "building"], "2024-01-03T00:00:00Z")
        failed = Issue(4, "f", "b", ["auto", "failed"], "2024-01-04T00:00:00Z")
        eligible = Issue(5, "e", "b", ["auto"], "2024-01-05T00:00:00Z")
        assert select_next([hold, blocked, building, failed, eligible], cfg) == eligible

    def test_failed_issue_is_not_retried(self, cfg):
        # A failed change must NOT be re-picked every poll — it waits for a human.
        failed = Issue(1, "f", "b", ["auto", "failed"], "2024-01-01T00:00:00Z")
        assert select_next([failed], cfg) is None

    def test_returns_none_when_all_issues_excluded(self, cfg):
        hold = Issue(1, "h", "b", ["auto", "hold"], "2024-01-01T00:00:00Z")
        assert select_next([hold], cfg) is None

    def test_returns_none_on_empty_list(self, cfg):
        assert select_next([], cfg) is None

    def test_uses_configured_exclusion_labels_not_hardcoded_literals(self):
        cfg = Config(
            repo_root=Path("/tmp/does-not-matter"),
            labels=Labels(hold="on-hold", blocked="stuck", building="wip"),
        )
        # Labeled "hold" (the *default* label name, not this cfg's "on-hold")
        # must NOT be excluded — proves exclusion set is read from cfg.labels.
        default_hold_labeled = Issue(1, "h", "b", ["auto", "hold"], "2024-01-01T00:00:00Z")
        configured_hold_labeled = Issue(2, "h2", "b", ["auto", "on-hold"], "2024-01-02T00:00:00Z")

        result = select_next([default_hold_labeled, configured_hold_labeled], cfg)

        assert result == default_hold_labeled


class TestMutations:
    def test_comment_invokes_gh_with_correct_args(self, cfg):
        with patch("selfevolve.github._run_gh", return_value="") as mock_run:
            comment(cfg, 42, "hello world")
        mock_run.assert_called_once_with(["issue", "comment", "42", "--body", "hello world"])

    def test_empty_body_substitutes_non_empty_placeholder(self, cfg):
        """Bug 2: `gh issue comment --body ''` exits non-zero, so an empty
        `body` must never reach `gh` verbatim — it must be substituted with
        a safe non-empty placeholder first."""
        with patch("selfevolve.github._run_gh", return_value="") as mock_run:
            comment(cfg, 42, "")
        args = mock_run.call_args[0][0]
        assert args[:4] == ["issue", "comment", "42", "--body"]
        body = args[4]
        assert body != ""
        assert body.strip() != ""

    def test_whitespace_only_body_substitutes_non_empty_placeholder(self, cfg):
        with patch("selfevolve.github._run_gh", return_value="") as mock_run:
            comment(cfg, 42, "   \n\t  ")
        args = mock_run.call_args[0][0]
        body = args[4]
        assert body != ""
        assert body.strip() != ""

    def test_non_empty_body_is_passed_through_unchanged(self, cfg):
        with patch("selfevolve.github._run_gh", return_value="") as mock_run:
            comment(cfg, 42, "a real reason")
        mock_run.assert_called_once_with(["issue", "comment", "42", "--body", "a real reason"])

    def test_add_label_invokes_gh_with_correct_args(self, cfg):
        with patch("selfevolve.github._run_gh", return_value="") as mock_run:
            add_label(cfg, 42, "building")
        mock_run.assert_called_once_with(["issue", "edit", "42", "--add-label", "building"])

    def test_remove_label_invokes_gh_with_correct_args(self, cfg):
        with patch("selfevolve.github._run_gh", return_value="") as mock_run:
            remove_label(cfg, 42, "building")
        mock_run.assert_called_once_with(["issue", "edit", "42", "--remove-label", "building"])

    def test_close_invokes_gh_with_correct_args(self, cfg):
        with patch("selfevolve.github._run_gh", return_value="") as mock_run:
            close(cfg, 42)
        mock_run.assert_called_once_with(["issue", "close", "42"])
