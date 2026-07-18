"""Tests for selfevolve.limits — the kill switch and deploy-rate cap.

`record_deploy`/`deploys_this_hour` are exercised via patched `time.time`
(patching `selfevolve.limits.time.time`) so the "last hour" window is
deterministic instead of racing the real wall clock.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from selfevolve.config import Config
from selfevolve.limits import deploys_this_hour, is_paused, over_rate, record_deploy


@pytest.fixture
def cfg(tmp_path) -> Config:
    return Config(repo_root=tmp_path, max_deploys_per_hour=3)


class TestIsPaused:
    def test_false_when_pause_file_absent(self, cfg):
        assert is_paused(cfg) is False

    def test_true_when_pause_file_present(self, cfg):
        cfg.pause_file.parent.mkdir(parents=True, exist_ok=True)
        cfg.pause_file.touch()
        assert is_paused(cfg) is True

    def test_reflects_file_removal(self, cfg):
        cfg.pause_file.parent.mkdir(parents=True, exist_ok=True)
        cfg.pause_file.touch()
        assert is_paused(cfg) is True
        cfg.pause_file.unlink()
        assert is_paused(cfg) is False


class TestRecordDeployAndCount:
    def test_zero_when_file_missing(self, cfg):
        assert deploys_this_hour(cfg) == 0

    def test_counts_a_single_recorded_deploy(self, cfg):
        with patch("selfevolve.limits.time.time", return_value=1_000_000.0):
            record_deploy(cfg)
        with patch("selfevolve.limits.time.time", return_value=1_000_000.0):
            assert deploys_this_hour(cfg) == 1

    def test_appends_one_line_per_call(self, cfg):
        with patch("selfevolve.limits.time.time", return_value=1_000_000.0):
            record_deploy(cfg)
            record_deploy(cfg)
            record_deploy(cfg)
        lines = cfg.deploy_count_file.read_text().splitlines()
        assert len(lines) == 3

    def test_only_counts_timestamps_within_the_last_hour(self, cfg):
        now = 1_000_000.0
        with patch("selfevolve.limits.time.time", return_value=now - 7200):  # 2h ago
            record_deploy(cfg)
        with patch("selfevolve.limits.time.time", return_value=now - 3700):  # just over 1h ago
            record_deploy(cfg)
        with patch("selfevolve.limits.time.time", return_value=now - 1800):  # 30m ago
            record_deploy(cfg)
        with patch("selfevolve.limits.time.time", return_value=now):
            record_deploy(cfg)

        with patch("selfevolve.limits.time.time", return_value=now):
            assert deploys_this_hour(cfg) == 2

    def test_boundary_exactly_3600_seconds_ago_counts(self, cfg):
        now = 1_000_000.0
        with patch("selfevolve.limits.time.time", return_value=now - 3600):
            record_deploy(cfg)
        with patch("selfevolve.limits.time.time", return_value=now):
            assert deploys_this_hour(cfg) == 1

    def test_ignores_corrupt_lines(self, cfg):
        cfg.deploy_count_file.parent.mkdir(parents=True, exist_ok=True)
        cfg.deploy_count_file.write_text("not-a-timestamp\n\n1000000.0\n")
        with patch("selfevolve.limits.time.time", return_value=1_000_000.0):
            assert deploys_this_hour(cfg) == 1


class TestOverRate:
    def test_false_below_cap(self, cfg):
        now = 1_000_000.0
        with patch("selfevolve.limits.time.time", return_value=now):
            record_deploy(cfg)
            record_deploy(cfg)
        with patch("selfevolve.limits.time.time", return_value=now):
            assert over_rate(cfg) is False

    def test_true_at_the_cap_boundary(self, cfg):
        now = 1_000_000.0
        with patch("selfevolve.limits.time.time", return_value=now):
            record_deploy(cfg)
            record_deploy(cfg)
            record_deploy(cfg)  # == max_deploys_per_hour (3)
        with patch("selfevolve.limits.time.time", return_value=now):
            assert over_rate(cfg) is True

    def test_true_above_the_cap(self, cfg):
        now = 1_000_000.0
        with patch("selfevolve.limits.time.time", return_value=now):
            for _ in range(5):
                record_deploy(cfg)
        with patch("selfevolve.limits.time.time", return_value=now):
            assert over_rate(cfg) is True

    def test_false_when_no_deploys_recorded(self, cfg):
        assert over_rate(cfg) is False
