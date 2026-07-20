"""Loop configuration — a frozen `Config` loaded from environment variables.

Every variable is prefixed `SELF_EVOLVE_` and optional; unset variables fall
back to the defaults below. See docs/superpowers/plans/2026-07-18-A-self-evolve-ship-loop.md
("Global Constraints") for where these values come from.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# The hard denylist (deterministic, not LLM-trusted) — verbatim from the
# plan's "Global Constraints" section. Do not add to this beyond what that
# section lists; later tasks apply it, this module only supplies it.
DEFAULT_DENYLIST: tuple[str, ...] = (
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
)

# self-evolve/selfevolve/config.py -> self-evolve/selfevolve -> self-evolve -> repo root
_REPO_ROOT = Path(__file__).resolve().parents[2]

_DEFAULT_TELEGRAM_CHAT = "6926015052"

# Values that count as "truthy" for boolean env vars (case-insensitive).
# Anything else, including unset/empty, is falsy.
_TRUTHY_ENV_VALUES = frozenset({"1", "true", "yes", "on"})


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _TRUTHY_ENV_VALUES


@dataclass(frozen=True)
class Labels:
    """The GitHub labels the loop drives an issue's lifecycle through."""

    auto: str = "auto"
    hold: str = "hold"
    blocked: str = "blocked"
    building: str = "building"
    shipped: str = "shipped"
    failed: str = "failed"


@dataclass(frozen=True)
class Config:
    repo_root: Path
    vps_host: str = "vps"
    poll_seconds: int = 60
    max_deploys_per_hour: int = 4
    labels: Labels = field(default_factory=Labels)
    # `None` here means "not explicitly provided" — __post_init__ derives the
    # real default from `repo_root` (not the module-global `_REPO_ROOT`), so
    # that direct construction (e.g. `Config(repo_root=tmp_path)`) and
    # `load_config()` behave identically. An explicit value always wins.
    pause_file: Path | None = None
    deploy_count_file: Path | None = None
    denylist: tuple[str, ...] = DEFAULT_DENYLIST
    telegram_chat: str = _DEFAULT_TELEGRAM_CHAT
    # The base/deploy branch the harness branches worktrees off of, the
    # daemon diffs `head_sha` against for the denylist gate, and the daemon
    # fast-forward-merges the vetted `head_sha` into before deploying. MUST
    # be the repo's actual deploy branch (e.g. `pdm_v0.1`, not `main`, in
    # repos where `main` isn't what's deployed).
    base_branch: str = "main"
    # Guarded no-write rehearsal mode (Task 6). Gates ONLY `ship.deploy` (and
    # therefore `ship.rollback`, which calls `deploy`) — see `selfevolve.ship`
    # for the exact behavior. Read-only production calls (`ship.smoke`,
    # `ship.deployed_commit`) are NOT gated by this flag: they're safe/useful
    # to run for real during a dry-run rehearsal.
    dry_run: bool = False

    def __post_init__(self) -> None:
        if self.pause_file is None:
            object.__setattr__(self, "pause_file", self.repo_root / "self-evolve" / "PAUSE")
        if self.deploy_count_file is None:
            object.__setattr__(
                self, "deploy_count_file", self.repo_root / "self-evolve" / ".deploy_count"
            )


def load_config() -> Config:
    """Build a `Config` from defaults, overridden by `SELF_EVOLVE_*` env vars."""
    repo_root = Path(os.environ["SELF_EVOLVE_REPO_ROOT"]) if "SELF_EVOLVE_REPO_ROOT" in os.environ else _REPO_ROOT

    # Leave pause_file/deploy_count_file unset (None) unless an env override
    # is present — Config.__post_init__ derives the default from repo_root.
    pause_file = Path(os.environ["SELF_EVOLVE_PAUSE_FILE"]) if "SELF_EVOLVE_PAUSE_FILE" in os.environ else None
    deploy_count_file = (
        Path(os.environ["SELF_EVOLVE_DEPLOY_COUNT_FILE"])
        if "SELF_EVOLVE_DEPLOY_COUNT_FILE" in os.environ
        else None
    )

    return Config(
        repo_root=repo_root,
        vps_host=os.environ.get("SELF_EVOLVE_VPS_HOST", "vps"),
        poll_seconds=int(os.environ.get("SELF_EVOLVE_POLL_SECONDS", "60")),
        max_deploys_per_hour=int(os.environ.get("SELF_EVOLVE_MAX_DEPLOYS_PER_HOUR", "4")),
        labels=Labels(),
        pause_file=pause_file,
        deploy_count_file=deploy_count_file,
        denylist=DEFAULT_DENYLIST,
        telegram_chat=os.environ.get("SELF_EVOLVE_TELEGRAM_CHAT", _DEFAULT_TELEGRAM_CHAT),
        dry_run=_env_flag("SELF_EVOLVE_DRY_RUN"),
        base_branch=os.environ.get("SELF_EVOLVE_BASE_BRANCH", "main"),
    )
