"""Tests for selfevolve.denylist — the deterministic protected-path gate.

Denylist patterns come verbatim from the "Global Constraints" section of
docs/superpowers/plans/2026-07-18-A-self-evolve-ship-loop.md:

    deploy/.env, **/*secret*, deploy/**, .github/**,
    backend/app/services/auth.py, backend/app/api/oauth.py,
    backend/app/api/signup.py, backend/app/api/password_reset.py,
    backend/app/core/security.py, backend/app/models/user.py,
    **/self-evolve/**, **/migrations/versions/**

The migrations pattern was corrected from the plan's literal
`migrations/versions/*` to `**/migrations/versions/**`: this repo's real
Alembic migrations live at `backend/migrations/versions/<rev>.py`, which the
un-prefixed, single-`*` pattern never matched (see the regression test
below).
"""

import pytest

from selfevolve.config import DEFAULT_DENYLIST
from selfevolve.denylist import denylist_violations, matches_denylist

PATTERNS = DEFAULT_DENYLIST

# Each listed "intended" match from the task brief, paired with the pattern
# it is meant to trip.
SHOULD_MATCH = [
    ("deploy/.env", "deploy/.env"),
    ("foo_secret.json", "**/*secret*"),
    ("backend/app/services/auth.py", "backend/app/services/auth.py"),
    ("backend/migrations/versions/xxxx_add_widgets.py", "**/migrations/versions/**"),
    ("self-evolve/selfevolve/daemon.py", "**/self-evolve/**"),
]

# Every individual pattern gets its own direct-hit case too, so all twelve
# denylist entries are exercised, not just the five called out in the brief.
ALL_PATTERN_HITS = [
    ("deploy/.env", "deploy/.env"),
    ("some/nested/dir/has_secret_stuff.txt", "**/*secret*"),
    ("deploy/nginx/pdm.conf", "deploy/**"),
    (".github/workflows/ci.yml", ".github/**"),
    ("backend/app/services/auth.py", "backend/app/services/auth.py"),
    ("backend/app/api/oauth.py", "backend/app/api/oauth.py"),
    ("backend/app/api/signup.py", "backend/app/api/signup.py"),
    ("backend/app/api/password_reset.py", "backend/app/api/password_reset.py"),
    ("backend/app/core/security.py", "backend/app/core/security.py"),
    ("backend/app/models/user.py", "backend/app/models/user.py"),
    ("self-evolve/selfevolve/daemon.py", "**/self-evolve/**"),
    ("nested/self-evolve/selfevolve/daemon.py", "**/self-evolve/**"),
    ("migrations/versions/0001_init.py", "**/migrations/versions/**"),
    ("backend/migrations/versions/0001_init.py", "**/migrations/versions/**"),
]

SHOULD_NOT_MATCH = [
    "frontend/src/energy/EnergyPage.tsx",
    "backend/app/api/energy.py",
]


@pytest.mark.parametrize("path, pattern", SHOULD_MATCH)
def test_brief_listed_paths_match_denylist(path, pattern):
    assert matches_denylist(path, PATTERNS) is True
    # each match is attributable to the pattern the brief names
    assert matches_denylist(path, [pattern]) is True


@pytest.mark.parametrize("path, pattern", ALL_PATTERN_HITS)
def test_every_denylist_pattern_has_a_direct_hit(path, pattern):
    assert matches_denylist(path, [pattern]) is True


@pytest.mark.parametrize("path", SHOULD_NOT_MATCH)
def test_ordinary_app_files_do_not_match(path):
    assert matches_denylist(path, PATTERNS) is False


def test_real_repo_migration_path_is_a_denylist_violation():
    """Regression: the real Alembic path is `backend/migrations/versions/<rev>.py`,
    not `migrations/versions/<rev>.py`. The old `migrations/versions/*` pattern
    (single `*`, no `**` prefix) never matched this, silently letting migration
    changes sail through the loop's "block+flag for human" gate."""
    assert matches_denylist("backend/migrations/versions/abcd_add_col.py", PATTERNS) is True
    violations = denylist_violations(
        ["backend/migrations/versions/abcd_add_col.py", "backend/app/api/energy.py"],
        PATTERNS,
    )
    assert violations == ["backend/migrations/versions/abcd_add_col.py"]


def test_matches_denylist_empty_patterns_never_matches():
    assert matches_denylist("deploy/.env", []) is False


def test_denylist_violations_returns_exactly_the_offending_subset():
    changed = [
        "frontend/src/energy/EnergyPage.tsx",
        "deploy/.env",
        "backend/app/api/energy.py",
        "backend/app/services/auth.py",
        "backend/migrations/versions/0002_add_column.py",
    ]
    violations = denylist_violations(changed, PATTERNS)
    assert violations == [
        "deploy/.env",
        "backend/app/services/auth.py",
        "backend/migrations/versions/0002_add_column.py",
    ]


def test_denylist_violations_empty_when_nothing_matches():
    changed = [
        "frontend/src/energy/EnergyPage.tsx",
        "backend/app/api/energy.py",
    ]
    assert denylist_violations(changed, PATTERNS) == []


def test_denylist_violations_preserves_input_order():
    changed = [
        "backend/app/models/user.py",
        "backend/app/api/energy.py",
        ".github/workflows/ci.yml",
    ]
    assert denylist_violations(changed, PATTERNS) == [
        "backend/app/models/user.py",
        ".github/workflows/ci.yml",
    ]


def test_default_denylist_has_exactly_the_twelve_global_constraint_patterns():
    assert set(DEFAULT_DENYLIST) == {
        "deploy/.env",
        "**/*secret*",
        "deploy/**",
        ".github/**",
        "backend/app/services/auth.py",
        "backend/app/api/oauth.py",
        "backend/app/api/signup.py",
        "backend/app/api/password_reset.py",
        "backend/app/core/security.py",
        "backend/app/models/user.py",
        "**/self-evolve/**",
        "**/migrations/versions/**",
    }
    assert len(DEFAULT_DENYLIST) == 12
