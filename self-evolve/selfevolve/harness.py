"""The per-issue harness: one headless Claude Code run in an isolated worktree.

Division of responsibility is the core safety property of the whole
self-evolve loop (see docs/superpowers/plans/2026-07-18-A-self-evolve-ship-loop.md,
"Global Constraints"): this module makes Claude Code IMPLEMENT one issue,
run ALL gates, and COMMIT to a throwaway branch inside a throwaway worktree,
then returns a structured `HarnessResult`. It never deploys, never pushes to
`main`, and never touches the VPS — all of that is deterministic Python in
`selfevolve.ship`, invoked later by the daemon (Task 5) only after the
daemon's own denylist check on the diff.

Two subprocess seams, and only two — `_run_git` and `_run_claude` — carry
every process this module launches. Tests patch exactly those two names and
never invoke the real `git worktree` machinery or the real `claude` binary.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from selfevolve.config import Config
from selfevolve.github import Issue
from selfevolve.prompts import HARNESS_SYSTEM, build_harness_prompt

Outcome = Literal["implemented", "gate_failed", "needs_clarification", "error"]

_VALID_OUTCOMES: frozenset[str] = frozenset(
    {"implemented", "gate_failed", "needs_clarification", "error"}
)

# Wall-clock budget for one headless `claude` run. Generous on purpose — a
# real issue implementation runs the pipeline (subagent-driven development +
# a Codex review pass + full backend/frontend gates), not a quick edit.
CLAUDE_TIMEOUT_SECONDS = 45 * 60


@dataclass
class HarnessResult:
    outcome: Outcome
    branch: str | None
    head_sha: str | None
    summary: str
    question: str | None
    detail: str


def _work_dir(cfg: Config, issue: Issue) -> Path:
    return cfg.repo_root / "self-evolve" / ".work" / f"issue-{issue.number}"


def _branch_name(issue: Issue) -> str:
    return f"auto/issue-{issue.number}"


def _run_git(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    """THE subprocess seam for every git worktree/branch/sha command this
    module runs. Tests patch `selfevolve.harness._run_git` and never touch
    the real repo's worktrees."""
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def _build_claude_argv(prompt: str, system_prompt: str) -> list[str]:
    """The exact headless invocation, verified against `claude --help`:

    - `-p`/`--print`: non-interactive, print-and-exit.
    - `--output-format json`: emit a single JSON result envelope on stdout
      instead of interactive/streaming output.
    - `--append-system-prompt`: layer our guardrails on top of the default
      system prompt (rather than replacing it wholesale).
    - `--permission-mode acceptEdits`: file edits proceed without a human
      approving each one (there is no human in this loop), while still
      going through Claude Code's normal tool gating rather than
      `--dangerously-skip-permissions`.

    Kept as its own function precisely so tests can assert on the exact
    argv, and so Task 6 can adjust flags in one place.
    """
    return [
        "claude",
        "-p",
        prompt,
        "--output-format",
        "json",
        "--append-system-prompt",
        system_prompt,
        "--permission-mode",
        "acceptEdits",
    ]


def _run_claude(
    argv: list[str], *, cwd: Path, timeout: float
) -> subprocess.CompletedProcess[str]:
    """THE subprocess seam for the headless `claude` invocation. Tests patch
    `selfevolve.harness._run_claude` and NEVER launch the real `claude`
    binary — the real run is exercised only in Task 6's guarded dry-run."""
    return subprocess.run(
        argv,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _extract_final_text(stdout: str) -> str | None:
    """Layer 1: parse the `--output-format json` envelope and pull out its
    final-text field. `None` if `stdout` isn't a JSON object or carries no
    usable text field."""
    try:
        envelope = json.loads(stdout)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(envelope, dict):
        return None
    text = envelope.get("result")
    if not isinstance(text, str):
        return None
    return text


_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


def _extract_outcome_json(text: str) -> dict | None:
    """Layer 2: find the harness's own `{"outcome": ...}` JSON line inside
    the final assistant text. Defensive against trailing prose, code
    fences, or the object not being alone on its own line — tries, in
    order: the whole text verbatim, each non-blank line from the bottom up,
    then the last brace-delimited substring."""

    def _as_outcome_dict(candidate: str) -> dict | None:
        try:
            parsed = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            return None
        if isinstance(parsed, dict) and "outcome" in parsed:
            return parsed
        return None

    whole = _as_outcome_dict(text.strip())
    if whole is not None:
        return whole

    for line in reversed(text.splitlines()):
        stripped = line.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        if not stripped:
            continue
        found = _as_outcome_dict(stripped)
        if found is not None:
            return found

    match = _JSON_OBJECT_RE.search(text)
    if match is not None:
        found = _as_outcome_dict(match.group(0))
        if found is not None:
            return found

    return None


def _current_head(cfg: Config, worktree: Path) -> str | None:
    result = _run_git(["rev-parse", "HEAD"], cwd=worktree)
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def run_issue(cfg: Config, issue: Issue) -> HarnessResult:
    """Run one issue end-to-end through the harness: worktree -> headless
    Claude Code -> parsed result -> worktree cleanup (always, via finally).
    """
    worktree = _work_dir(cfg, issue)
    branch = _branch_name(issue)

    try:
        add_result = _run_git(
            ["worktree", "add", "-b", branch, str(worktree), "main"],
            cwd=cfg.repo_root,
        )
        if add_result.returncode != 0:
            return HarnessResult(
                outcome="error",
                branch=None,
                head_sha=None,
                summary="",
                question=None,
                detail=f"git worktree add failed (exit {add_result.returncode}): "
                f"{add_result.stderr.strip()}",
            )

        base_sha = _current_head(cfg, worktree)

        prompt = build_harness_prompt(issue)
        argv = _build_claude_argv(prompt, HARNESS_SYSTEM)

        try:
            claude_result = _run_claude(argv, cwd=worktree, timeout=CLAUDE_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            return HarnessResult(
                outcome="error",
                branch=None,
                head_sha=None,
                summary="",
                question=None,
                detail=f"claude run exceeded {CLAUDE_TIMEOUT_SECONDS}s timeout",
            )

        if claude_result.returncode != 0:
            return HarnessResult(
                outcome="error",
                branch=None,
                head_sha=None,
                summary="",
                question=None,
                detail=f"claude exited {claude_result.returncode}: "
                f"{claude_result.stderr.strip()}",
            )

        final_text = _extract_final_text(claude_result.stdout)
        if final_text is None:
            return HarnessResult(
                outcome="error",
                branch=None,
                head_sha=None,
                summary="",
                question=None,
                detail=f"unparseable claude --output-format json envelope: "
                f"{claude_result.stdout!r}",
            )

        parsed = _extract_outcome_json(final_text)
        if parsed is None:
            return HarnessResult(
                outcome="error",
                branch=None,
                head_sha=None,
                summary="",
                question=None,
                detail=f"no parseable outcome JSON in final message: {final_text!r}",
            )

        outcome = parsed.get("outcome")
        if outcome not in _VALID_OUTCOMES:
            return HarnessResult(
                outcome="error",
                branch=None,
                head_sha=None,
                summary="",
                question=None,
                detail=f"invalid outcome value {outcome!r} in: {final_text!r}",
            )

        head_sha = _current_head(cfg, worktree)
        made_commits = bool(head_sha) and head_sha != base_sha
        result_branch = branch if made_commits else None
        result_head_sha = head_sha if made_commits else None

        summary = parsed.get("summary") or ""
        question = parsed.get("question")
        if not isinstance(question, str):
            question = None

        return HarnessResult(
            outcome=outcome,
            branch=result_branch,
            head_sha=result_head_sha,
            summary=summary,
            question=question,
            detail="",
        )
    finally:
        _run_git(["worktree", "remove", "--force", str(worktree)], cwd=cfg.repo_root)
