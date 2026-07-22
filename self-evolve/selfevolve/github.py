"""Thin wrapper over the `gh` GitHub CLI for finding and reporting on issues.

Every `gh` invocation — read or write — flows through the single private
helper `_run_gh`, so tests need to patch exactly one seam
(`selfevolve.github._run_gh`) to avoid touching the real `gh` binary or the
network. Public functions never call `subprocess` directly.

Label *names* used in logic (which label marks an issue as eligible, on
hold, blocked, etc.) are always read from `cfg.labels` rather than
hardcoded, so they stay in sync with Task 1's `Config`/`Labels` defaults and
any environment-driven overrides.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass

from selfevolve.config import Config


@dataclass
class Issue:
    number: int
    title: str
    body: str
    labels: list[str]
    created_at: str


def _run_gh(args: list[str]) -> str:
    """Run `gh <args>`, returning stdout. Raises `CalledProcessError` on failure."""
    result = subprocess.run(
        ["gh", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def list_open_auto_issues(cfg: Config) -> list[Issue]:
    """Open issues labeled `cfg.labels.auto`, as parsed `Issue`s."""
    stdout = _run_gh(
        [
            "issue",
            "list",
            "--label",
            cfg.labels.auto,
            "--state",
            "open",
            "--json",
            "number,title,body,labels,createdAt",
        ]
    )
    return [
        Issue(
            number=item["number"],
            title=item["title"],
            body=item["body"],
            labels=[label["name"] for label in item["labels"]],
            created_at=item["createdAt"],
        )
        for item in json.loads(stdout)
    ]


def select_next(issues: list[Issue], cfg: Config) -> Issue | None:
    """The oldest (by `created_at`) issue not labeled hold/blocked/building/failed.

    `failed` is excluded so a change that failed its gates (or a transient
    flake) is NOT retried on every poll forever — it waits for a human, who
    re-triggers it by removing the `failed` label (same model as `blocked`).

    Returns `None` if `issues` is empty or every issue is excluded.
    """
    excluded_labels = {
        cfg.labels.hold,
        cfg.labels.blocked,
        cfg.labels.building,
        cfg.labels.failed,
    }
    eligible = [issue for issue in issues if excluded_labels.isdisjoint(issue.labels)]
    if not eligible:
        return None
    return min(eligible, key=lambda issue: issue.created_at)


_EMPTY_COMMENT_PLACEHOLDER = "(no details provided)"


def comment(cfg: Config, number: int, body: str) -> None:
    """Post an issue comment. `gh issue comment --body ''` exits non-zero
    (raising `CalledProcessError`), so a blank/whitespace-only `body` —
    which can legitimately happen upstream, e.g. a harness failure whose
    detail was empty — is substituted with a safe non-empty placeholder
    before ever reaching `gh`, rather than letting an empty comment crash
    the caller."""
    if not body or not body.strip():
        body = _EMPTY_COMMENT_PLACEHOLDER
    _run_gh(["issue", "comment", str(number), "--body", body])


def add_label(cfg: Config, number: int, label: str) -> None:
    _run_gh(["issue", "edit", str(number), "--add-label", label])


def remove_label(cfg: Config, number: int, label: str) -> None:
    _run_gh(["issue", "edit", str(number), "--remove-label", label])


def close(cfg: Config, number: int) -> None:
    _run_gh(["issue", "close", str(number)])
