import os
import sys
from unittest.mock import patch

import pytest

# Add project root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from scripts.setup_thingsboard import ThingsBoardSetup


@pytest.fixture
def tb_setup():
    with patch("scripts.setup_thingsboard.Config") as mock_config:
        mock_config.THINGSBOARD_URL = "http://test-tb:9090"
        mock_config.THINGSBOARD_USERNAME = "user"
        mock_config.THINGSBOARD_PASSWORD = "pass"
        setup = ThingsBoardSetup()
        setup.token = "fake-token"
        return setup

def test_get_notification_target_id_found(tb_setup):
    with patch("httpx.get") as mock_get:
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {
            "data": [{"name": "Target A", "id": {"id": "id-a"}}]
        }
        
        result = tb_setup.get_notification_target_id("Target A")
        assert result == "id-a"
        mock_get.assert_called_once()

def test_get_notification_target_id_not_found(tb_setup):
    with patch("httpx.get") as mock_get:
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {
            "data": [{"name": "Target B", "id": {"id": "id-b"}}]
        }
        
        result = tb_setup.get_notification_target_id("Target A")
        assert result is None

def test_create_notification_template_new(tb_setup):
    with patch("httpx.get") as mock_get, patch("httpx.post") as mock_post:
        # Check exists -> empty
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {"data": []}
        
        # Create -> success
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {"id": {"id": "new-template-id"}}
        
        result = tb_setup.create_notification_template("New Template", {})
        assert result == "new-template-id"
        mock_post.assert_called_once()

def test_create_notification_template_existing(tb_setup):
    with patch("httpx.get") as mock_get, patch("httpx.post") as mock_post:
        # Check exists -> found
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {
            "data": [{"name": "Existing Template", "id": {"id": "existing-id"}}]
        }
        
        result = tb_setup.create_notification_template("Existing Template", {})
        assert result == "existing-id"
        mock_post.assert_not_called()

def test_create_notification_rule_new(tb_setup):
    with patch("httpx.get") as mock_get, patch("httpx.post") as mock_post:
        # Check exists -> empty
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {"data": []}
        
        # Create -> success
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {"id": {"id": "new-rule-id"}}
        
        result = tb_setup.create_notification_rule("New Rule", "tpl-id", "target-id")
        assert result == "new-rule-id"
        mock_post.assert_called_once()
