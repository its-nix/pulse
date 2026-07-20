"""Ship primitives: deploy, smoke-test, and roll back the live VPS deploy.

This module encodes the VERIFIED VPS deploy playbook (repo plan doc:
docs/superpowers/plans/2026-07-18-A-self-evolve-ship-loop.md, "Global
Constraints" + Task 3) as deterministic Python. **The LLM never deploys** —
the daemon (Task 5) calls these functions to perform the actual ship.

`/root/pdm` on the VPS is a PLAIN EXTRACTED TREE, not a git checkout, reached
over passwordless SSH via the host alias `cfg.vps_host` (default `"vps"`).
`git archive | tar -x` only adds/overwrites files — it never deletes a file
that a commit removed, so `deploy` must explicitly `rm -rf` + re-extract any
directory the shipped range deleted files from (gated by `deleted_files`;
see the module-level note above `_DELETE_GATED_PATHS` for why both
`frontend/src` and `backend/app` are covered by that one flag).

Every ssh/git/curl invocation — read or write — flows through the single
private helper `_run`, so tests need to patch exactly one seam
(`selfevolve.ship._run`) to avoid touching the real VPS or network. No other
function in this module calls `subprocess` directly.
"""

from __future__ import annotations

import json
import logging
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

from selfevolve.config import Config

logger = logging.getLogger(__name__)

# Tailnet-only HTTPS endpoint the live demo is served on (see
# .superpowers/sdd/deploy-report.md) — reachable from the VPS itself via its
# own tailscale interface, which is why smoke checks run the curl calls over
# ssh rather than assuming the daemon's own host is on the tailnet.
SERVE_HOST = "https://vps.tailee691f.ts.net"

# Seeded demo user (see .superpowers/sdd/deploy-report.md) used for the
# wrong-password smoke regression: a WRONG password for a REAL user must
# fail via the timing-equalized dummy-verify path with a clean 401
# "bad_credentials", never a 500 — a 500 here has repeatedly signaled a
# broken deploy.
LOGIN_SMOKE_USERNAME = "arik"
LOGIN_SMOKE_BAD_PASSWORD = "wrong-password-smoke-check"  # noqa: S105 (not a real secret)

DEFAULT_LOG_TAIL_LINES = 200

# `git archive | tar -x` never deletes files a commit removed, so a source
# file dropped by the shipped commit range lingers on the VPS and can break
# the build. Each of these paths is nuked with `rm -rf` and re-extracted
# from `sha` when `deploy(..., deleted_files=True)` — gated by the single
# flag because the reasoning ("stale deleted source breaks the build")
# applies identically to both frontend and backend source trees.
_DELETE_GATED_PATHS: tuple[str, ...] = ("frontend/src", "backend/app")

_REMOTE_ROOT = "/root/pdm"
_DEPLOYED_SHA_FILE = f"{_REMOTE_ROOT}/.deployed_sha"


class DeployError(RuntimeError):
    """Raised when a deploy (or deploy-adjacent) step exits non-zero."""


@dataclass
class SmokeResult:
    ok: bool
    checks: dict[str, str]


def _run(cmd: str, *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Execute *cmd* as a shell command.

    THE single subprocess seam for this module: every ssh/git-archive/curl
    invocation goes through here (directly, or via `_ssh`/`_archive_to_vps`,
    which themselves call only this). Tests patch `selfevolve.ship._run` and
    never touch the network or the real VPS.
    """
    return subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True)


def _ssh(cfg: Config, remote_cmd: str) -> subprocess.CompletedProcess[str]:
    """Run `remote_cmd` on the VPS over the passwordless ssh alias."""
    return _run(f"ssh {shlex.quote(cfg.vps_host)} {shlex.quote(remote_cmd)}")


def _archive_to_vps(cfg: Config, sha: str, pathspec: str = "") -> subprocess.CompletedProcess[str]:
    """`git archive <sha> [pathspec] | ssh <vps_host> 'tar -x -C /root/pdm'`.

    Run from `cfg.repo_root` (never a subdir — a subdir mangles the paths
    `tar` extracts on the other end).

    `sha` is `shlex.quote`d before entering this shell string — it can be an
    attacker-influenced ref (self-evolve ships LLM-authored branches), and
    this whole command runs under `subprocess.run(..., shell=True)` on the
    *local* host, so an unquoted sha with shell metacharacters would execute
    locally, not just on the VPS.
    """
    archive_cmd = f"git archive --format=tar {shlex.quote(sha)}"
    if pathspec:
        archive_cmd = f"{archive_cmd} {pathspec}"
    remote_cmd = shlex.quote(f"tar -x -C {_REMOTE_ROOT}")
    return _run(f"{archive_cmd} | ssh {shlex.quote(cfg.vps_host)} {remote_cmd}", cwd=cfg.repo_root)


def _require_ok(step: str, result: subprocess.CompletedProcess[str]) -> None:
    if result.returncode != 0:
        raise DeployError(f"{step} failed (exit {result.returncode}): {result.stderr.strip()}")


# Sentinel the remote probe echoes when `.deployed_sha` does not exist yet, so
# a genuinely-missing marker (bootstrap) is distinguishable from an SSH failure.
_NO_DEPLOYED_SHA = "__SELFEVOLVE_NO_DEPLOYED_SHA__"


def deployed_commit(cfg: Config) -> str:
    """The git sha currently live on the VPS, as recorded by the last `deploy`.

    BOOTSTRAP: on a VPS the daemon has never deployed to, `.deployed_sha` does
    not exist. Rather than fail, fall back to the `base_branch` tip — the
    last-known-good the current change branched from — so a first-run rollback
    still targets a sane commit; the first successful `deploy` then writes the
    marker for every subsequent run. An SSH/connectivity failure is NOT treated
    as bootstrap: the probe below only reports "missing" when SSH itself
    SUCCEEDED but the file was absent, so a broken link raises instead of
    silently masquerading as a fresh box.
    """
    probe = _ssh(
        cfg,
        f"if [ -f {_DEPLOYED_SHA_FILE} ]; then cat {_DEPLOYED_SHA_FILE}; "
        f"else echo {_NO_DEPLOYED_SHA}; fi",
    )
    _require_ok("read deployed sha", probe)  # SSH itself must have succeeded.
    value = probe.stdout.strip()
    if value == _NO_DEPLOYED_SHA:
        fallback = _run(f"git rev-parse {shlex.quote(cfg.base_branch)}", cwd=cfg.repo_root)
        if fallback.returncode != 0:
            raise DeployError(
                f"bootstrap: {_DEPLOYED_SHA_FILE} missing and base_branch "
                f"{cfg.base_branch!r} could not be resolved: {fallback.stderr.strip()}"
            )
        return fallback.stdout.strip()
    return value


def _dry_run_steps(sha: str, *, migrated: bool, deleted_files: bool) -> list[str]:
    """The step sequence `deploy` WOULD run for `sha`, in order — mirrors the
    real conditional logic in `deploy` below exactly, so the logged plan is
    never allowed to drift from what a real (non-dry-run) deploy would do."""
    steps = [f"archive {sha} -> {_REMOTE_ROOT}"]
    if deleted_files:
        for path in _DELETE_GATED_PATHS:
            steps.append(f"rm -rf {_REMOTE_ROOT}/{path}")
            steps.append(f"re-extract {path} from {sha}")
    steps.append(f"{_REMOTE_ROOT}/frontend: npm run build")
    steps.append(f"{_REMOTE_ROOT}/deploy: docker compose build backend && up -d --force-recreate backend")
    if migrated:
        steps.append(f"{_REMOTE_ROOT}/deploy: docker compose exec backend alembic upgrade head")
    steps.append(f"record deployed sha -> {sha}")
    return steps


def deploy(cfg: Config, sha: str, *, migrated: bool, deleted_files: bool) -> None:
    """Ship `sha` to the VPS: archive -> (conditional stale-file cleanup) ->
    frontend build -> backend rebuild -> (conditional migration) -> record.

    Raises `DeployError` on the first step that exits non-zero (later steps
    are not attempted).

    DRY_RUN (`cfg.dry_run`): logs the exact step sequence this call WOULD run
    and returns immediately WITHOUT making any real ssh/subprocess call —
    i.e. without ever reaching `_run` (the single subprocess seam this whole
    module funnels through). Because `rollback` calls `deploy`, this also
    neutralizes `rollback` under dry-run. Read-only production calls
    (`smoke`, `deployed_commit`) are NOT gated by `cfg.dry_run` — they stay
    real so a dry-run rehearsal can still observe live state.
    """
    if cfg.dry_run:
        for step in _dry_run_steps(sha, migrated=migrated, deleted_files=deleted_files):
            logger.info("[DRY_RUN] would run: %s", step)
        return

    _require_ok("archive", _archive_to_vps(cfg, sha))

    if deleted_files:
        for path in _DELETE_GATED_PATHS:
            _require_ok(f"rm -rf {path}", _ssh(cfg, f"rm -rf {_REMOTE_ROOT}/{path}"))
            _require_ok(f"re-extract {path}", _archive_to_vps(cfg, sha, path))

    _require_ok(
        "frontend build",
        _ssh(cfg, f"cd {_REMOTE_ROOT}/frontend && npm run build"),
    )
    _require_ok(
        "backend rebuild",
        _ssh(
            cfg,
            f"cd {_REMOTE_ROOT}/deploy && docker compose build backend && "
            "docker compose up -d --force-recreate --no-deps backend",
        ),
    )

    # Migration runs AFTER `docker compose up --force-recreate` above, not
    # before — this is mechanism-forced, not a bug: alembic runs via
    # `docker compose exec -T backend`, so it must exec into the already
    # rebuilt+running container. Mitigated by: (a) migration-bearing changes
    # are on the self-evolve DENYLIST, so an autonomous ship blocks+flags
    # them for a human instead of auto-deploying — `migrated=True` only
    # happens under human supervision; (b) Postgres DDL is transactional, so
    # a failed migration self-rolls-back its own schema change; (c) any
    # `DeployError` here still triggers the daemon's (Task 5) code rollback.
    if migrated:
        _require_ok(
            "migrate",
            _ssh(
                cfg,
                f"cd {_REMOTE_ROOT}/deploy && docker compose exec -T backend "
                "uv run --no-sync alembic upgrade head",
            ),
        )

    _require_ok(
        "record deployed sha",
        _ssh(cfg, f"echo -n {shlex.quote(sha)} > {_DEPLOYED_SHA_FILE}"),
    )


def rollback(cfg: Config, to_sha: str) -> None:
    """Redeploy `to_sha` verbatim — called when `smoke` fails after a ship.

    Never re-runs migrations on rollback: `alembic upgrade head` has no
    "downgrade to sha" primitive, and blindly running it while pointing
    older code at a possibly-newer schema is unsafe; schema rollback safety
    is out of scope here and is the caller's responsibility before
    triggering one. This `migrated=False` rollback is safe in autonomous
    mode precisely because migration-bearing changes are denylisted
    (human-gated) — an autonomous ship never produces a deployed schema an
    auto-rollback would need to downgrade; a human running a supervised
    migration deploy owns schema rollback for that deploy.
    `deleted_files` is always treated as True: since the
    direction of the rollback (older-vs-newer file layout) is not tracked
    by this function's signature, always cleaning + re-extracting the
    delete-gated paths is the safe default (a no-op re-extract is cheap;
    stale lingering files are not).
    """
    deploy(cfg, to_sha, migrated=False, deleted_files=True)


def range_deleted_files(base: str, head: str) -> bool:
    """True if any commit in `base..head` deleted a file.

    `--no-renames` is deliberate: with rename detection on, an in-tree
    rename under `frontend/src`/`backend/app` (the two `_DELETE_GATED_PATHS`)
    shows up as a rename, not a delete, and would never trip this flag — so
    `deploy` would skip the `rm -rf` + re-extract cleanup and leave the
    stale pre-rename file sitting on the VPS. `--no-renames` forces git to
    report a rename as delete(old path)+add(new path), so the cleanup is
    correctly triggered.
    """
    result = _run(f"git diff --diff-filter=D --no-renames --name-only {base}..{head}")
    if result.returncode != 0:
        raise DeployError(f"git diff failed (exit {result.returncode}): {result.stderr.strip()}")
    return bool(result.stdout.strip())


def range_has_migration(base: str, head: str) -> bool:
    """True if `base..head` added/changed a path under `backend/migrations/versions/`."""
    result = _run(f"git diff --name-only {base}..{head}")
    if result.returncode != 0:
        raise DeployError(f"git diff failed (exit {result.returncode}): {result.stderr.strip()}")
    return any("backend/migrations/versions/" in line for line in result.stdout.splitlines())


def _curl_status(cfg: Config, method: str, path: str) -> str:
    """Issue `curl -X <method> <SERVE_HOST><path>` over ssh; return the HTTP status code (or an error string)."""
    remote_cmd = f'curl -s -o /dev/null -w "%{{http_code}}" -X {method} {SERVE_HOST}{path}'
    result = _ssh(cfg, remote_cmd)
    if result.returncode != 0:
        return f"curl failed (exit {result.returncode}): {result.stderr.strip()}"
    return result.stdout.strip()


def _check_login_bad_credentials(cfg: Config) -> str:
    """The critical regression check: a WRONG password for a real seeded
    user must return a clean 401 "bad_credentials", never a 500."""
    payload = json.dumps(
        {
            "username": LOGIN_SMOKE_USERNAME,
            "password": LOGIN_SMOKE_BAD_PASSWORD,
            "totp_code": "000000",
        }
    )
    escaped_payload = payload.replace('"', '\\"')
    remote_cmd = (
        f'curl -s -w "\\n%{{http_code}}" -X POST -H "Content-Type: application/json" '
        f'-d "{escaped_payload}" {SERVE_HOST}/api/auth/login'
    )
    result = _ssh(cfg, remote_cmd)
    if result.returncode != 0:
        return f"curl failed (exit {result.returncode}): {result.stderr.strip()}"

    output = result.stdout.rstrip("\n")
    body, _, status = output.rpartition("\n")
    status = status.strip()

    if status != "401":
        return f"{status or 'no status'} (expected 401 bad_credentials): {body.strip()!r}"
    if "bad_credentials" not in body:
        return f"401 but body missing bad_credentials: {body.strip()!r}"
    return "401 bad_credentials"


def _check_backend_log_clean(cfg: Config, tail_lines: int) -> str:
    result = _ssh(cfg, f"cd {_REMOTE_ROOT}/deploy && docker compose logs --tail={tail_lines} backend")
    if result.returncode != 0:
        return f"log fetch failed (exit {result.returncode}): {result.stderr.strip()}"
    log = result.stdout
    if "ERROR" in log or "Traceback" in log:
        return "ERROR/Traceback found in backend log"
    return "clean"


def smoke(cfg: Config, *, log_tail_lines: int = DEFAULT_LOG_TAIL_LINES) -> SmokeResult:
    """Post-deploy smoke test against the live tailnet-only serve host.

    Every check is recorded in `.checks` regardless of outcome; `.ok` is
    True only if all of them pass.
    """
    checks: dict[str, str] = {
        "app_root": _curl_status(cfg, "GET", "/"),
        "signup_enabled": _curl_status(cfg, "GET", "/api/auth/signup/enabled"),
        "login_bad_credentials": _check_login_bad_credentials(cfg),
        "backend_log": _check_backend_log_clean(cfg, log_tail_lines),
    }
    ok = (
        checks["app_root"] == "200"
        and checks["signup_enabled"] == "200"
        and checks["login_bad_credentials"] == "401 bad_credentials"
        and checks["backend_log"] == "clean"
    )
    return SmokeResult(ok=ok, checks=checks)
