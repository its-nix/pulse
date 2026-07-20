"""Tests for selfevolve.config — the frozen Config dataclass + load_config()."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from selfevolve.config import DEFAULT_DENYLIST, Config, Labels, load_config


def test_config_is_frozen():
    cfg = load_config()
    with pytest.raises(FrozenInstanceError):
        cfg.vps_host = "other"  # type: ignore[misc]


def test_load_config_defaults(monkeypatch):
    for var in [
        "SELF_EVOLVE_VPS_HOST",
        "SELF_EVOLVE_POLL_SECONDS",
        "SELF_EVOLVE_MAX_DEPLOYS_PER_HOUR",
        "SELF_EVOLVE_TELEGRAM_CHAT",
        "SELF_EVOLVE_REPO_ROOT",
        "SELF_EVOLVE_PAUSE_FILE",
        "SELF_EVOLVE_DEPLOY_COUNT_FILE",
        "SELF_EVOLVE_BASE_BRANCH",
    ]:
        monkeypatch.delenv(var, raising=False)

    cfg = load_config()

    assert isinstance(cfg, Config)
    assert cfg.vps_host == "vps"
    assert cfg.poll_seconds == 60
    assert cfg.max_deploys_per_hour == 4
    assert cfg.telegram_chat == "6926015052"
    assert cfg.denylist == DEFAULT_DENYLIST
    assert cfg.base_branch == "main"
    assert isinstance(cfg.repo_root, Path)
    assert isinstance(cfg.pause_file, Path)
    assert isinstance(cfg.deploy_count_file, Path)
    assert cfg.pause_file.name == "PAUSE"
    assert cfg.pause_file.parent.name == "self-evolve"


def test_repo_root_defaults_to_the_actual_repo_root():
    cfg = load_config()
    # self-evolve/ is a direct child of repo_root
    assert (cfg.repo_root / "self-evolve").is_dir()
    assert (cfg.repo_root / "backend").is_dir()
    assert (cfg.repo_root / "frontend").is_dir()


def test_default_labels():
    cfg = load_config()
    assert isinstance(cfg.labels, Labels)
    assert cfg.labels.auto == "auto"
    assert cfg.labels.hold == "hold"
    assert cfg.labels.blocked == "blocked"
    assert cfg.labels.building == "building"
    assert cfg.labels.shipped == "shipped"
    assert cfg.labels.failed == "failed"


def test_load_config_env_overrides(monkeypatch):
    monkeypatch.setenv("SELF_EVOLVE_VPS_HOST", "staging-vps")
    monkeypatch.setenv("SELF_EVOLVE_POLL_SECONDS", "15")
    monkeypatch.setenv("SELF_EVOLVE_MAX_DEPLOYS_PER_HOUR", "2")
    monkeypatch.setenv("SELF_EVOLVE_TELEGRAM_CHAT", "12345")

    cfg = load_config()

    assert cfg.vps_host == "staging-vps"
    assert cfg.poll_seconds == 15
    assert cfg.max_deploys_per_hour == 2
    assert cfg.telegram_chat == "12345"


def test_load_config_path_env_overrides(monkeypatch, tmp_path):
    custom_root = tmp_path / "custom-repo"
    custom_root.mkdir()
    custom_pause = tmp_path / "CUSTOM_PAUSE"
    custom_count = tmp_path / "custom_deploy_count"

    monkeypatch.setenv("SELF_EVOLVE_REPO_ROOT", str(custom_root))
    monkeypatch.setenv("SELF_EVOLVE_PAUSE_FILE", str(custom_pause))
    monkeypatch.setenv("SELF_EVOLVE_DEPLOY_COUNT_FILE", str(custom_count))

    cfg = load_config()

    assert cfg.repo_root == custom_root
    assert cfg.pause_file == custom_pause
    assert cfg.deploy_count_file == custom_count


def test_direct_construction_derives_paths_from_given_repo_root(tmp_path):
    """Config(repo_root=tmp_path) must NOT silently fall back to the real
    repo's self-evolve/PAUSE and .deploy_count (regression: the old
    default_factory closed over the module-global _REPO_ROOT instead of the
    instance's repo_root field)."""
    cfg = Config(repo_root=tmp_path)

    assert cfg.pause_file == tmp_path / "self-evolve" / "PAUSE"
    assert cfg.deploy_count_file == tmp_path / "self-evolve" / ".deploy_count"
    assert str(tmp_path) in str(cfg.pause_file)
    assert str(tmp_path) in str(cfg.deploy_count_file)


def test_direct_construction_explicit_paths_win_over_derived_default(tmp_path):
    custom_pause = tmp_path / "elsewhere" / "PAUSE"
    custom_count = tmp_path / "elsewhere" / "count"

    cfg = Config(repo_root=tmp_path, pause_file=custom_pause, deploy_count_file=custom_count)

    assert cfg.pause_file == custom_pause
    assert cfg.deploy_count_file == custom_count


def test_denylist_is_a_tuple_of_str():
    cfg = load_config()
    assert isinstance(cfg.denylist, tuple)
    assert all(isinstance(p, str) for p in cfg.denylist)


class TestDryRunEnv:
    """Task 6: `SELF_EVOLVE_DRY_RUN` -> `Config.dry_run`."""

    def test_dry_run_defaults_false_when_absent(self, monkeypatch):
        monkeypatch.delenv("SELF_EVOLVE_DRY_RUN", raising=False)
        cfg = load_config()
        assert cfg.dry_run is False

    @pytest.mark.parametrize("value", ["1", "true", "True", "TRUE", "yes", "on"])
    def test_dry_run_truthy_values(self, monkeypatch, value):
        monkeypatch.setenv("SELF_EVOLVE_DRY_RUN", value)
        cfg = load_config()
        assert cfg.dry_run is True

    @pytest.mark.parametrize("value", ["0", "false", "False", "no", "off", ""])
    def test_dry_run_falsy_values(self, monkeypatch, value):
        monkeypatch.setenv("SELF_EVOLVE_DRY_RUN", value)
        cfg = load_config()
        assert cfg.dry_run is False

    def test_direct_construction_dry_run_defaults_false(self, tmp_path):
        cfg = Config(repo_root=tmp_path)
        assert cfg.dry_run is False

    def test_direct_construction_dry_run_explicit_true(self, tmp_path):
        cfg = Config(repo_root=tmp_path, dry_run=True)
        assert cfg.dry_run is True


class TestBaseBranchEnv:
    """`SELF_EVOLVE_BASE_BRANCH` -> `Config.base_branch` — the base/deploy
    branch the harness branches off of and the daemon diffs/merges against.
    Defaults to `"main"`, but repos whose real deploy branch isn't `main`
    (e.g. this repo's `pdm_v0.1`) must be able to override it."""

    def test_defaults_to_main_when_absent(self, monkeypatch):
        monkeypatch.delenv("SELF_EVOLVE_BASE_BRANCH", raising=False)
        cfg = load_config()
        assert cfg.base_branch == "main"

    def test_env_override(self, monkeypatch):
        monkeypatch.setenv("SELF_EVOLVE_BASE_BRANCH", "pdm_v0.1")
        cfg = load_config()
        assert cfg.base_branch == "pdm_v0.1"

    def test_direct_construction_defaults_to_main(self, tmp_path):
        cfg = Config(repo_root=tmp_path)
        assert cfg.base_branch == "main"

    def test_direct_construction_explicit_value(self, tmp_path):
        cfg = Config(repo_root=tmp_path, base_branch="pdm_v0.1")
        assert cfg.base_branch == "pdm_v0.1"
