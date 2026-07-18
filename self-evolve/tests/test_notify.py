"""Tests for selfevolve.notify — best-effort Telegram notification.

Every test patches ``selfevolve.notify._run`` — the single subprocess seam
— so the real `hermes` binary is never launched. The one property that
matters most here: `notify` must NEVER raise, under any failure mode.
"""

from __future__ import annotations

import subprocess
from unittest.mock import patch

import pytest

from selfevolve.config import Config
from selfevolve.notify import notify


@pytest.fixture
def cfg(tmp_path) -> Config:
    return Config(repo_root=tmp_path, telegram_chat="6926015052")


class TestNotify:
    def test_invokes_hermes_send_with_configured_chat_and_text(self, cfg):
        with patch(
            "selfevolve.notify._run",
            return_value=subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
        ) as mock_run:
            notify(cfg, "issue #7: shipped abc123")

        mock_run.assert_called_once_with(
            ["hermes", "send", "--to", "telegram:6926015052", "issue #7: shipped abc123"]
        )

    def test_uses_configured_chat_not_a_hardcoded_literal(self, tmp_path):
        cfg = Config(repo_root=tmp_path, telegram_chat="999")
        with patch(
            "selfevolve.notify._run",
            return_value=subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
        ) as mock_run:
            notify(cfg, "hi")
        assert mock_run.call_args.args[0][3] == "telegram:999"

    def test_never_raises_on_missing_hermes_binary(self, cfg):
        with patch("selfevolve.notify._run", side_effect=FileNotFoundError("hermes: not found")):
            notify(cfg, "should not raise")  # must not raise

    def test_never_raises_on_nonzero_exit(self, cfg):
        with patch(
            "selfevolve.notify._run",
            return_value=subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="boom"),
        ):
            notify(cfg, "should not raise")  # must not raise

    def test_never_raises_on_timeout(self, cfg):
        with patch(
            "selfevolve.notify._run",
            side_effect=subprocess.TimeoutExpired(cmd=["hermes"], timeout=15),
        ):
            notify(cfg, "should not raise")  # must not raise

    def test_never_raises_on_arbitrary_exception(self, cfg):
        with patch("selfevolve.notify._run", side_effect=RuntimeError("unexpected")):
            notify(cfg, "should not raise")  # must not raise
