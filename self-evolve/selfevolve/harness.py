"""The per-issue harness: one headless Claude Code run in an isolated worktree.

Division of responsibility is the core safety property of the whole
self-evolve loop (see docs/superpowers/plans/2026-07-18-A-self-evolve-ship-loop.md,
"Global Constraints"): this module makes Claude Code IMPLEMENT one issue,
run ALL gates, and COMMIT to a throwaway branch inside a throwaway worktree,
then returns a structured `HarnessResult`. It never deploys, never pushes to
`cfg.base_branch` (the repo's configured deploy branch), and never touches
the VPS — all of that is deterministic Python in `selfevolve.ship`, invoked
later by the daemon (Task 5) only after the daemon's own denylist check on
the diff.

Two subprocess seams, and only two — `_run_git` and `_run_claude` — carry
every process this module launches. Tests patch exactly those two names and
never invoke the real `git worktree` machinery or the real `claude` binary.
"""

from __future__ import annotations

import json
import os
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
    - `--permission-mode bypassPermissions`: the agent runs its tools —
      including the MUTATING ones autonomous implementation requires
      (`git commit`, `npm`/`uv` for the gates) — without a per-action
      approver, because there is no human in this loop. A live dry-run
      proved `acceptEdits` blocks exactly these operations ("requires
      approval" with no approver), so the agent could edit but never
      commit or gate. This is user-authorized and safe within the design:
      the agent runs in an ISOLATED throwaway git worktree, it CANNOT
      deploy, and the real production boundary is the DOWNSTREAM
      deterministic ship-gate (denylist diff-check + vetted-sha merge +
      smoke + auto-rollback in daemon.py/ship.py), NOT this permission
      level.

    Kept as its own function precisely so tests can assert on the exact
    argv, and so the flags live in one place.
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
        "bypassPermissions",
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


_DETAIL_TRUNCATE_LIMIT = 4000


def _truncate(text: str, limit: int = _DETAIL_TRUNCATE_LIMIT) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"... [truncated, {len(text)} chars total]"


def _extract_outcome_json(text: str) -> dict | None:
    """Layer 2, STRICT and fail-closed: find the harness's own final
    `{"outcome": ...}` JSON line inside the final assistant text.

    The contract (see `prompts.py`) is that Claude's very last message ends
    with exactly one STANDALONE JSON line. To defend against a failure
    narration that merely *mentions* an example like
    `{"outcome": "implemented"}` mid-sentence — Claude explaining what a
    success report would have looked like, say — this deliberately does
    NOT scan for brace-delimited substrings anywhere in the text, and does
    NOT match a JSON object embedded inside a longer prose line.

    Scans non-blank lines from the END of `text`. A line that is only a
    markdown code-fence marker (```` ``` ```` or ```` ```json ````) is
    treated as blank and skipped rather than merged into an adjacent line.
    Returns the parsed dict from the FIRST (bottom-most) line whose ENTIRE
    stripped content is a JSON object — starts with `{`, ends with `}` —
    that parses via `json.loads` into a `dict` containing an `"outcome"`
    key. Any other content sharing that line disqualifies it: a regex
    substring match is NOT sufficient, the whole stripped line must be the
    JSON object.

    Returns `None` if no line qualifies. Callers MUST treat `None` as
    `outcome="error"` (fail closed) and must NOT fall back to any
    substring/regex harvesting of prose to recover an outcome.
    """
    for raw_line in reversed(text.splitlines()):
        stripped = raw_line.strip()
        if stripped in ("```", "```json"):
            continue
        if len(stripped) >= 6 and stripped.startswith("```") and stripped.endswith("```"):
            stripped = stripped[3:-3].strip()
        if not stripped:
            continue
        if not (stripped.startswith("{") and stripped.endswith("}")):
            continue
        try:
            parsed = json.loads(stripped)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(parsed, dict) and "outcome" in parsed:
            return parsed
    return None


def _current_head(cfg: Config, worktree: Path) -> str | None:
    result = _run_git(["rev-parse", "HEAD"], cwd=worktree)
    if result.returncode != 0:
        return None
    return result.stdout.strip()


# Untracked dependency dirs a fresh `git worktree` lacks (a worktree contains
# only TRACKED files; these are gitignored), without which the gates fail for
# missing deps rather than a real defect. Shared read-only from the main
# checkout via symlink so the gates run against already-installed deps.
_SHARED_DEP_DIRS: tuple[str, ...] = ("frontend/node_modules", "backend/.venv")


def _provision_worktree_deps(cfg: Config, worktree: Path) -> None:
    """Best-effort: symlink the main checkout's untracked dependency dirs into
    the fresh worktree so `npm`/`uv` gates are runnable. Skips silently if a
    source is missing or the link cannot be created — a genuine dep problem
    then surfaces as an honest gate failure, not a masked one."""
    for rel in _SHARED_DEP_DIRS:
        src = cfg.repo_root / rel
        dst = worktree / rel
        try:
            if src.exists() and not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(src, dst, target_is_directory=True)
        except OSError:
            # Best-effort only: a failed link just means that gate must
            # install its own deps (or fail honestly). Never abort the run.
            pass


def run_issue(cfg: Config, issue: Issue) -> HarnessResult:
    """Run one issue end-to-end through the harness: worktree -> headless
    Claude Code -> parsed result -> worktree cleanup (always, via finally).
    """
    worktree = _work_dir(cfg, issue)
    branch = _branch_name(issue)

    try:
        add_result = _run_git(
            ["worktree", "add", "-b", branch, str(worktree), cfg.base_branch],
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

        # Make the worktree's gates runnable by sharing the main checkout's
        # installed deps (node_modules, .venv) — a fresh worktree lacks them.
        _provision_worktree_deps(cfg, worktree)

        prompt = build_harness_prompt(issue)
        argv = _build_claude_argv(prompt, HARNESS_SYSTEM)

        # FAIL CLOSED region: from invoking the claude seam through parsing
        # its output, ANY exception — a missing `claude` binary
        # (FileNotFoundError), any other OSError, a timeout, or a bug in our
        # own parsing code — must become outcome="error", never propagate
        # out of run_issue and never be mistaken for outcome="implemented".
        # Explicit `return`s below (nonzero exit, unparseable envelope, no
        # standalone outcome JSON, invalid outcome literal) exit this `try`
        # normally and are NOT routed through the `except` clauses.
        try:
            claude_result = _run_claude(argv, cwd=worktree, timeout=CLAUDE_TIMEOUT_SECONDS)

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
                    detail="unparseable claude --output-format json envelope: "
                    f"{_truncate(claude_result.stdout)!r}",
                )

            parsed = _extract_outcome_json(final_text)
            if parsed is None:
                return HarnessResult(
                    outcome="error",
                    branch=None,
                    head_sha=None,
                    summary="",
                    question=None,
                    detail="no standalone final outcome JSON line in final message: "
                    f"{_truncate(final_text)!r}",
                )

            outcome = parsed.get("outcome")
            if outcome not in _VALID_OUTCOMES:
                return HarnessResult(
                    outcome="error",
                    branch=None,
                    head_sha=None,
                    summary="",
                    question=None,
                    detail=f"invalid outcome value {outcome!r} in: {_truncate(final_text)!r}",
                )
        except subprocess.TimeoutExpired:
            return HarnessResult(
                outcome="error",
                branch=None,
                head_sha=None,
                summary="",
                question=None,
                detail=f"claude run exceeded {CLAUDE_TIMEOUT_SECONDS}s timeout",
            )
        except Exception as exc:
            return HarnessResult(
                outcome="error",
                branch=None,
                head_sha=None,
                summary="",
                question=None,
                detail=f"claude invocation/parsing failed: {exc!r}",
            )

        head_sha = _current_head(cfg, worktree)
        made_commits = bool(head_sha) and head_sha != base_sha

        summary = parsed.get("summary") or ""
        question = parsed.get("question")
        if not isinstance(question, str):
            question = None

        if outcome == "implemented":
            # Only outcome that may ever expose branch/head_sha — the
            # daemon in Task 5 ships to production keyed off
            # outcome=="implemented", but as defense-in-depth it must also
            # be unable to accidentally ship a known-failed/ambiguous run
            # by keying off branch presence alone.
            result_branch = branch if made_commits else None
            result_head_sha = head_sha if made_commits else None
            result_detail = ""
        else:
            result_branch = None
            result_head_sha = None
            result_detail = (
                f"outcome={outcome!r}; a commit exists on branch {branch!r} at "
                f"{head_sha!r} but is not exposed via branch/head_sha because "
                "the outcome is not 'implemented'"
                if made_commits
                else ""
            )
            # The daemon surfaces `detail` verbatim for gate_failed/error
            # (see selfevolve.daemon._failed) and `question` for
            # needs_clarification (see selfevolve.daemon._blocked). If
            # Claude's own outcome JSON omitted the field the daemon will
            # actually show a human, the failure reason must never be
            # silently lost — fall back to the full final assistant text
            # (truncated) rather than an empty string.
            if not result_detail:
                result_detail = _truncate(final_text)
            if outcome == "needs_clarification" and not question:
                question = _truncate(final_text)

        return HarnessResult(
            outcome=outcome,
            branch=result_branch,
            head_sha=result_head_sha,
            summary=summary,
            question=question,
            detail=result_detail,
        )
    finally:
        _run_git(["worktree", "remove", "--force", str(worktree)], cwd=cfg.repo_root)
        # The worktree is disposable per-issue and so is the `auto/issue-N`
        # branch it was checked out onto: the daemon (selfevolve.daemon
        # `_merge_to_main`) fast-forward-merges the immutable `head_sha`
        # commit object into `cfg.base_branch`, never this branch ref, so
        # deleting the branch here — after run_issue has already returned
        # any head_sha it needs to the caller — cannot lose vetted work.
        # `-D` (not `-d`) because a not-yet-merged-into-HEAD branch is
        # exactly the expected case; a nonzero exit (branch already gone,
        # e.g. a retried worktree add that never created it) is tolerated,
        # not treated as an error.
        _run_git(["branch", "-D", branch], cwd=cfg.repo_root)
