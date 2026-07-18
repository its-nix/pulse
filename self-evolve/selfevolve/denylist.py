"""Deterministic denylist matcher.

This is the hard, non-LLM-trusted gate described in the "Global Constraints"
section of docs/superpowers/plans/2026-07-18-A-self-evolve-ship-loop.md: after
the harness implements a change, the daemon diffs the branch against `main`
and checks every changed path against these patterns *in Python*, never
trusting the LLM to have self-policed them.

Matching is fnmatch-style, where `*` (and therefore `**`) already crosses
`/` — `fnmatch.translate` compiles `*` to a DOTALL `.*`, so plain `fnmatch`
does not distinguish `*` from `**` the way shell globbing does. The one
wrinkle is a *leading* `**/`: because the pattern also contains a literal
`/`, `fnmatch.fnmatch("self-evolve/x.py", "**/self-evolve/**")` fails since
there is no leading path segment for the literal `/` to consume. We handle
that by also trying the pattern with a leading `**/` stripped, so a
`**/`-prefixed pattern matches both "somewhere nested" and "at the repo
root".
"""

from __future__ import annotations

import fnmatch
from collections.abc import Iterable, Sequence


def _candidate_patterns(pattern: str) -> tuple[str, ...]:
    """Return the pattern(s) to try `fnmatch` against for one glob entry."""
    if pattern.startswith("**/"):
        return (pattern, pattern[len("**/") :])
    return (pattern,)


def matches_denylist(path: str, patterns: Sequence[str]) -> bool:
    """True if `path` matches any of `patterns` (fnmatch-style, `**` = any depth)."""
    normalized = path.lstrip("/")
    for pattern in patterns:
        for candidate in _candidate_patterns(pattern):
            if fnmatch.fnmatch(normalized, candidate):
                return True
    return False


def denylist_violations(changed_paths: Iterable[str], patterns: Sequence[str]) -> list[str]:
    """The subset of `changed_paths` that match any pattern in `patterns`."""
    return [path for path in changed_paths if matches_denylist(path, patterns)]
