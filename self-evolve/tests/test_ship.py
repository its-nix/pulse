"""Tests for selfevolve.ship — deploy/smoke/rollback primitives.

Every test patches ``selfevolve.ship._run`` — the single subprocess seam
through which every ssh/git-archive/curl invocation in this module flows —
so no real network or VPS access is exercised, and the real deploy never
runs here (that happens in Task 6's guarded dry-run).
"""

from __future__ import annotations

import shlex
import subprocess
from unittest.mock import patch

import pytest

from selfevolve.config import Config
from selfevolve.ship import (
    DeployError,
    SmokeResult,
    deploy,
    deployed_commit,
    range_deleted_files,
    range_has_migration,
    rollback,
    smoke,
)


@pytest.fixture
def cfg(tmp_path) -> Config:
    return Config(repo_root=tmp_path, vps_host="vps")


def _ok(stdout: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout, stderr="")


def _fail(stderr: str = "boom") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr=stderr)


class TestDeploySequence:
    def test_minimal_sequence_no_deletes_no_migration(self, cfg):
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            deploy(cfg, "abc123", migrated=False, deleted_files=False)

        cmds = [c.args[0] for c in mock_run.call_args_list]
        assert cmds == [
            "git archive --format=tar abc123 | ssh vps 'tar -x -C /root/pdm'",
            "ssh vps 'cd /root/pdm/frontend && npm run build'",
            "ssh vps 'cd /root/pdm/deploy && docker compose build backend && "
            "docker compose up -d --force-recreate --no-deps backend'",
            "ssh vps 'echo -n abc123 > /root/pdm/.deployed_sha'",
        ]

    def test_archive_runs_from_repo_root_never_a_subdir(self, cfg):
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            deploy(cfg, "abc123", migrated=False, deleted_files=False)

        archive_call = mock_run.call_args_list[0]
        assert archive_call.args[0].startswith("git archive --format=tar abc123")
        assert archive_call.kwargs.get("cwd") == cfg.repo_root

    def test_deleted_files_adds_rm_and_reextract_for_frontend_and_backend(self, cfg):
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            deploy(cfg, "abc123", migrated=False, deleted_files=True)

        cmds = [c.args[0] for c in mock_run.call_args_list]
        assert cmds == [
            "git archive --format=tar abc123 | ssh vps 'tar -x -C /root/pdm'",
            "ssh vps 'rm -rf /root/pdm/frontend/src'",
            "git archive --format=tar abc123 frontend/src | ssh vps 'tar -x -C /root/pdm'",
            "ssh vps 'rm -rf /root/pdm/backend/app'",
            "git archive --format=tar abc123 backend/app | ssh vps 'tar -x -C /root/pdm'",
            "ssh vps 'cd /root/pdm/frontend && npm run build'",
            "ssh vps 'cd /root/pdm/deploy && docker compose build backend && "
            "docker compose up -d --force-recreate --no-deps backend'",
            "ssh vps 'echo -n abc123 > /root/pdm/.deployed_sha'",
        ]

    def test_no_delete_steps_when_deleted_files_false(self, cfg):
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            deploy(cfg, "abc123", migrated=False, deleted_files=False)

        cmds = [c.args[0] for c in mock_run.call_args_list]
        assert not any("rm -rf" in cmd for cmd in cmds)

    def test_migrated_adds_alembic_upgrade_step(self, cfg):
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            deploy(cfg, "abc123", migrated=True, deleted_files=False)

        cmds = [c.args[0] for c in mock_run.call_args_list]
        assert (
            "ssh vps 'cd /root/pdm/deploy && docker compose exec -T backend "
            "uv run --no-sync alembic upgrade head'" in cmds
        )
        # migrate happens after backend rebuild, before recording the sha
        rebuild_idx = next(i for i, c in enumerate(cmds) if "docker compose build backend" in c)
        migrate_idx = next(i for i, c in enumerate(cmds) if "alembic upgrade head" in c)
        record_idx = next(i for i, c in enumerate(cmds) if ".deployed_sha" in c)
        assert rebuild_idx < migrate_idx < record_idx

    def test_no_migrate_step_when_migrated_false(self, cfg):
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            deploy(cfg, "abc123", migrated=False, deleted_files=False)

        cmds = [c.args[0] for c in mock_run.call_args_list]
        assert not any("alembic" in cmd for cmd in cmds)

    def test_full_sequence_order_with_both_flags(self, cfg):
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            deploy(cfg, "abc123", migrated=True, deleted_files=True)

        cmds = [c.args[0] for c in mock_run.call_args_list]

        def idx(substr):
            return next(i for i, c in enumerate(cmds) if substr in c)

        assert idx("git archive --format=tar abc123 |") < idx("rm -rf /root/pdm/frontend/src")
        assert idx("rm -rf /root/pdm/frontend/src") < idx("frontend/src | ssh")
        assert idx("frontend/src | ssh") < idx("rm -rf /root/pdm/backend/app")
        assert idx("rm -rf /root/pdm/backend/app") < idx("backend/app | ssh")
        assert idx("backend/app | ssh") < idx("npm run build")
        assert idx("npm run build") < idx("docker compose build backend")
        assert idx("docker compose build backend") < idx("alembic upgrade head")
        assert idx("alembic upgrade head") < idx(".deployed_sha")

    def test_raises_deploy_error_on_step_failure(self, cfg):
        with patch("selfevolve.ship._run", return_value=_fail("archive exploded")):
            with pytest.raises(DeployError):
                deploy(cfg, "abc123", migrated=False, deleted_files=False)

    def test_stops_after_first_failing_step(self, cfg):
        # archive succeeds, frontend build fails -> backend rebuild + record must NOT run
        results = [_ok(), _fail("npm build failed")]
        with patch("selfevolve.ship._run", side_effect=results) as mock_run:
            with pytest.raises(DeployError, match="frontend build"):
                deploy(cfg, "abc123", migrated=False, deleted_files=False)
        assert mock_run.call_count == 2

    def test_uses_configured_vps_host_not_a_hardcoded_literal(self, tmp_path):
        cfg = Config(repo_root=tmp_path, vps_host="my-other-host")
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            deploy(cfg, "abc123", migrated=False, deleted_files=False)
        cmds = [c.args[0] for c in mock_run.call_args_list]
        assert all("ssh my-other-host" in c for c in cmds if "ssh" in c)
        assert not any("ssh vps" in c for c in cmds)

    def test_sha_with_shell_metacharacters_is_quoted_in_archive_command(self, cfg):
        dangerous_sha = "abc; touch /tmp/pwned"
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            deploy(cfg, dangerous_sha, migrated=False, deleted_files=False)
        cmds = [c.args[0] for c in mock_run.call_args_list]
        archive_cmd = cmds[0]
        assert "git archive --format=tar abc; touch /tmp/pwned" not in archive_cmd
        assert shlex.quote(dangerous_sha) in archive_cmd
        record_cmd = next(c for c in cmds if ".deployed_sha" in c)
        assert f"echo -n {dangerous_sha} >" not in record_cmd
        assert shlex.quote(dangerous_sha) in record_cmd

    def test_vps_host_with_shell_metacharacters_is_quoted(self, tmp_path):
        dangerous_host = "vps; rm -rf /"
        cfg = Config(repo_root=tmp_path, vps_host=dangerous_host)
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            deploy(cfg, "abc123", migrated=False, deleted_files=False)
        cmds = [c.args[0] for c in mock_run.call_args_list]
        for cmd in cmds:
            assert f"ssh {dangerous_host} " not in cmd
        assert any(shlex.quote(dangerous_host) in c for c in cmds)


class TestDryRun:
    """Task 6: `cfg.dry_run` gates ONLY the write path (`deploy`/`rollback`,
    since `rollback` calls `deploy`). Read-only calls (`smoke`,
    `deployed_commit`) are exercised separately and are NOT gated — see
    TestDeployedCommit/TestSmoke, which construct `cfg` with the default
    `dry_run=False` and still hit `_run` for real (mocked)."""

    def test_deploy_dry_run_never_calls_the_subprocess_seam(self, tmp_path):
        cfg = Config(repo_root=tmp_path, vps_host="vps", dry_run=True)
        with patch("selfevolve.ship._run") as mock_run:
            result = deploy(cfg, "abc123", migrated=True, deleted_files=True)
        mock_run.assert_not_called()
        assert result is None

    def test_deploy_dry_run_never_calls_ssh_or_archive_helpers(self, tmp_path):
        cfg = Config(repo_root=tmp_path, vps_host="vps", dry_run=True)
        with (
            patch("selfevolve.ship._ssh") as mock_ssh,
            patch("selfevolve.ship._archive_to_vps") as mock_archive,
        ):
            deploy(cfg, "abc123", migrated=True, deleted_files=True)
        mock_ssh.assert_not_called()
        mock_archive.assert_not_called()

    def test_deploy_dry_run_logs_the_would_run_sequence(self, tmp_path, caplog):
        import logging

        cfg = Config(repo_root=tmp_path, vps_host="vps", dry_run=True)
        with caplog.at_level(logging.INFO, logger="selfevolve.ship"):
            deploy(cfg, "abc123", migrated=True, deleted_files=True)
        logged = "\n".join(caplog.messages)
        assert "abc123" in logged
        assert "npm run build" in logged
        assert "alembic upgrade head" in logged
        assert "rm -rf" in logged
        assert "record deployed sha" in logged.lower() or "deployed sha" in logged

    def test_deploy_dry_run_false_behaves_exactly_as_before(self, cfg):
        # cfg fixture has dry_run=False (the dataclass default) — the real
        # sequence must still run through _run, unaffected by Task 6.
        assert cfg.dry_run is False
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            deploy(cfg, "abc123", migrated=False, deleted_files=False)
        assert mock_run.called

    def test_rollback_dry_run_never_calls_the_subprocess_seam(self, tmp_path):
        cfg = Config(repo_root=tmp_path, vps_host="vps", dry_run=True)
        with patch("selfevolve.ship._run") as mock_run:
            rollback(cfg, "prev999")
        mock_run.assert_not_called()

    def test_dry_run_does_not_affect_smoke(self, tmp_path):
        cfg = Config(repo_root=tmp_path, vps_host="vps", dry_run=True)
        responses = [
            _ok("200"),
            _ok("200"),
            _ok('{"detail":"bad_credentials"}\n401'),
            _ok("harmless info line\n"),
        ]
        with patch("selfevolve.ship._run", side_effect=responses) as mock_run:
            result = smoke(cfg)
        assert mock_run.called
        assert result.ok is True

    def test_dry_run_does_not_affect_deployed_commit(self, tmp_path):
        cfg = Config(repo_root=tmp_path, vps_host="vps", dry_run=True)
        with patch("selfevolve.ship._run", return_value=_ok("abc123\n")) as mock_run:
            sha = deployed_commit(cfg)
        assert mock_run.called
        assert sha == "abc123"


class TestDeployedCommit:
    def test_reads_deployed_sha_from_vps(self, cfg):
        # Probe returns a real sha (not the missing-marker sentinel) → returned
        # verbatim, and no bootstrap git rev-parse is needed (single call).
        with patch("selfevolve.ship._run", return_value=_ok("abc123\n")) as mock_run:
            sha = deployed_commit(cfg)
        assert sha == "abc123"
        mock_run.assert_called_once()
        probe_cmd = mock_run.call_args_list[0].args[0]
        assert "/root/pdm/.deployed_sha" in probe_cmd
        assert "ssh vps" in probe_cmd

    def test_raises_deploy_error_when_ssh_fails(self, cfg):
        # SSH itself failing (non-zero) is NOT bootstrap — it must raise, never
        # silently fall back to the base branch as if the box were fresh.
        with patch("selfevolve.ship._run", return_value=_fail("connection refused")):
            with pytest.raises(DeployError):
                deployed_commit(cfg)

    def test_bootstrap_falls_back_to_base_branch_when_marker_missing(self, tmp_path):
        cfg = Config(repo_root=tmp_path, vps_host="vps", base_branch="pdm_v0.1")
        # 1st _run = the ssh probe → SSH ok but file absent → sentinel.
        # 2nd _run = git rev-parse <base_branch> → the bootstrap fallback sha.
        with patch(
            "selfevolve.ship._run",
            side_effect=[_ok("__SELFEVOLVE_NO_DEPLOYED_SHA__\n"), _ok("basetip9\n")],
        ) as mock_run:
            sha = deployed_commit(cfg)
        assert sha == "basetip9"
        assert mock_run.call_count == 2
        assert "git rev-parse" in mock_run.call_args_list[1].args[0]
        assert "pdm_v0.1" in mock_run.call_args_list[1].args[0]

    def test_bootstrap_raises_if_base_branch_unresolved(self, tmp_path):
        cfg = Config(repo_root=tmp_path, vps_host="vps", base_branch="pdm_v0.1")
        with patch(
            "selfevolve.ship._run",
            side_effect=[_ok("__SELFEVOLVE_NO_DEPLOYED_SHA__\n"), _fail("unknown revision")],
        ):
            with pytest.raises(DeployError):
                deployed_commit(cfg)


class TestRollback:
    def test_rollback_redeploys_the_given_sha(self, cfg):
        with patch("selfevolve.ship.deploy") as mock_deploy:
            rollback(cfg, "prev999")
        mock_deploy.assert_called_once_with(cfg, "prev999", migrated=False, deleted_files=True)

    def test_rollback_never_runs_migrations(self, cfg):
        # end-to-end through the real deploy(), via the _run seam
        with patch("selfevolve.ship._run", return_value=_ok()) as mock_run:
            rollback(cfg, "prev999")
        cmds = [c.args[0] for c in mock_run.call_args_list]
        assert not any("alembic" in cmd for cmd in cmds)


class TestRangeHelpers:
    def test_range_deleted_files_true_when_diff_lists_paths(self):
        with patch("selfevolve.ship._run", return_value=_ok("frontend/src/old.ts\n")) as mock_run:
            assert range_deleted_files("base", "head") is True
        mock_run.assert_called_once_with(
            "git diff --diff-filter=D --no-renames --name-only base..head"
        )

    def test_range_deleted_files_false_when_diff_empty(self):
        with patch("selfevolve.ship._run", return_value=_ok("")):
            assert range_deleted_files("base", "head") is False

    def test_range_deleted_files_raises_on_git_failure(self):
        with patch("selfevolve.ship._run", return_value=_fail("bad revision")):
            with pytest.raises(DeployError):
                range_deleted_files("base", "head")

    def test_range_has_migration_true_when_versions_path_present(self):
        diff = "backend/app/api/energy.py\nbackend/migrations/versions/1234_add_col.py\n"
        with patch("selfevolve.ship._run", return_value=_ok(diff)) as mock_run:
            assert range_has_migration("base", "head") is True
        mock_run.assert_called_once_with("git diff --name-only base..head")

    def test_range_has_migration_false_when_no_versions_path(self):
        diff = "backend/app/api/energy.py\nfrontend/src/App.tsx\n"
        with patch("selfevolve.ship._run", return_value=_ok(diff)):
            assert range_has_migration("base", "head") is False

    def test_range_has_migration_raises_on_git_failure(self):
        with patch("selfevolve.ship._run", return_value=_fail("bad revision")):
            with pytest.raises(DeployError):
                range_has_migration("base", "head")

    def test_range_has_migration_false_for_non_backend_versions_path(self):
        diff = "docs/migrations/versions/example.py\nfrontend/src/App.tsx\n"
        with patch("selfevolve.ship._run", return_value=_ok(diff)):
            assert range_has_migration("base", "head") is False

    def test_range_has_migration_true_for_backend_versions_path(self):
        diff = "backend/migrations/versions/1234_add.py\n"
        with patch("selfevolve.ship._run", return_value=_ok(diff)):
            assert range_has_migration("base", "head") is True


class TestSmoke:
    def test_ok_true_when_all_checks_pass(self, cfg):
        responses = [
            _ok("200"),
            _ok("200"),
            _ok('{"detail":"bad_credentials"}\n401'),
            _ok("harmless info line\n"),
        ]
        with patch("selfevolve.ship._run", side_effect=responses):
            result = smoke(cfg)
        assert isinstance(result, SmokeResult)
        assert result.ok is True
        assert result.checks["app_root"] == "200"
        assert result.checks["signup_enabled"] == "200"
        assert result.checks["login_bad_credentials"] == "401 bad_credentials"
        assert result.checks["backend_log"] == "clean"

    def test_ok_false_when_login_body_lacks_bad_credentials_marker(self, cfg):
        responses = [
            _ok("200"),
            _ok("200"),
            _ok("some body without the word\n401"),
            _ok("clean log, nothing bad here\n"),
        ]
        with patch("selfevolve.ship._run", side_effect=responses):
            result = smoke(cfg)
        assert result.ok is False
        assert result.checks["login_bad_credentials"] != "401 bad_credentials"

    def test_ok_false_when_login_check_returns_500(self, cfg):
        responses = [
            _ok("200"),
            _ok("200"),
            _ok('{"detail":"internal_error"}\n500'),
            _ok("harmless info line\n"),
        ]
        with patch("selfevolve.ship._run", side_effect=responses):
            result = smoke(cfg)
        assert result.ok is False
        assert "500" in result.checks["login_bad_credentials"]
        assert result.checks["login_bad_credentials"] != "401 bad_credentials"

    def test_ok_false_when_app_root_non_200(self, cfg):
        responses = [
            _ok("502"),
            _ok("200"),
            _ok('{"detail":"bad_credentials"}\n401'),
            _ok("harmless info line\n"),
        ]
        with patch("selfevolve.ship._run", side_effect=responses):
            result = smoke(cfg)
        assert result.ok is False
        assert result.checks["app_root"] == "502"

    def test_ok_false_when_signup_endpoint_non_200(self, cfg):
        responses = [
            _ok("200"),
            _ok("404"),
            _ok('{"detail":"bad_credentials"}\n401'),
            _ok("harmless info line\n"),
        ]
        with patch("selfevolve.ship._run", side_effect=responses):
            result = smoke(cfg)
        assert result.ok is False
        assert result.checks["signup_enabled"] == "404"

    def test_ok_false_when_backend_log_has_error(self, cfg):
        responses = [
            _ok("200"),
            _ok("200"),
            _ok('{"detail":"bad_credentials"}\n401'),
            _ok("startup ok\nERROR: something broke\n"),
        ]
        with patch("selfevolve.ship._run", side_effect=responses):
            result = smoke(cfg)
        assert result.ok is False
        assert "ERROR" in result.checks["backend_log"]

    def test_ok_false_when_backend_log_has_traceback(self, cfg):
        responses = [
            _ok("200"),
            _ok("200"),
            _ok('{"detail":"bad_credentials"}\n401'),
            _ok("Traceback (most recent call last):\n"),
        ]
        with patch("selfevolve.ship._run", side_effect=responses):
            result = smoke(cfg)
        assert result.ok is False

    def test_login_check_uses_seeded_user_and_a_wrong_password(self, cfg):
        with patch("selfevolve.ship._run", return_value=_ok("200")) as mock_run:
            smoke(cfg)
        login_call = mock_run.call_args_list[2]
        cmd = login_call.args[0]
        assert "/api/auth/login" in cmd
        assert "arik" in cmd
        assert "-X POST" in cmd

    def test_all_checks_recorded_even_when_some_fail(self, cfg):
        responses = [_ok("500"), _ok("500"), _ok("body\n500"), _ok("ERROR\n")]
        with patch("selfevolve.ship._run", side_effect=responses):
            result = smoke(cfg)
        assert set(result.checks.keys()) == {
            "app_root",
            "signup_enabled",
            "login_bad_credentials",
            "backend_log",
        }
