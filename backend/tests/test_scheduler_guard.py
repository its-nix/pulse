import os
from unittest.mock import patch

from app.main import should_start_scheduler


def test_guard_false_in_test_env():
    with patch.dict(os.environ, {"ENV": "test"}):
        assert should_start_scheduler() is False


def test_guard_false_when_simulator_disabled():
    with patch.dict(os.environ, {"ENV": "prod"}), \
         patch("app.main.settings") as mock_settings:
        mock_settings.simulator_enabled = False
        assert should_start_scheduler() is False


def test_guard_true_in_prod_with_simulator():
    with patch.dict(os.environ, {"ENV": "prod"}), \
         patch("app.main.settings") as mock_settings:
        mock_settings.simulator_enabled = True
        assert should_start_scheduler() is True
