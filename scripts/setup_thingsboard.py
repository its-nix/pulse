import logging
import os
import sys
from typing import Any, Dict, Optional

import httpx

# Add project root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.thingsboard_bridge.config import Config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ThingsBoardSetup:
    def __init__(self):
        self.base_url = Config.THINGSBOARD_URL.rstrip("/")
        self.username = Config.THINGSBOARD_USERNAME
        self.password = Config.THINGSBOARD_PASSWORD
        self.token = None

    def authenticate(self):
        logger.info("Authenticating...")
        try:
            response = httpx.post(
                f"{self.base_url}/api/auth/login",
                json={"username": self.username, "password": self.password},
            )
            response.raise_for_status()
            self.token = response.json()["token"]
            logger.info("Authentication successful.")
        except Exception as e:
            logger.error(f"Authentication failed: {e}")
            sys.exit(1)

    def get_headers(self) -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "X-Authorization": f"Bearer {self.token}",
        }

    def get_device_profile_id(self, name: str) -> Optional[str]:
        try:
            response = httpx.get(
                f"{self.base_url}/api/deviceProfileInfo/default",  # This gets default, not by name
                headers=self.get_headers(),
            )
            # To find by name, we need to list or search.
            # /api/deviceProfiles?pageSize=10&page=0&textSearch=name
            response = httpx.get(
                f"{self.base_url}/api/deviceProfiles",
                params={"pageSize": 10, "page": 0, "textSearch": name},
                headers=self.get_headers(),
            )
            response.raise_for_status()
            data = response.json()
            for profile in data["data"]:
                if profile["name"] == name:
                    return profile["id"]["id"]
        except Exception as e:
            logger.error(f"Error checking device profile {name}: {e}")
        return None

    def create_device_profile(self, name: str, description: str = ""):
        profile_id = self.get_device_profile_id(name)
        if profile_id:
            logger.info(f"Device profile '{name}' already exists (ID: {profile_id}).")
            return profile_id

        logger.info(f"Creating device profile '{name}'...")
        payload = {
            "name": name,
            "description": description,
            "type": "DEFAULT",
            "transportType": "DEFAULT",
            "provisionType": "DISABLED",
            "profileData": {
                "configuration": {"type": "DEFAULT"},
                "transportConfiguration": {"type": "DEFAULT"},
                "alarms": None,  # No alarm rules as requested
                "provisionConfiguration": {"type": "DISABLED"},
            },
        }

        try:
            response = httpx.post(
                f"{self.base_url}/api/deviceProfile",
                json=payload,
                headers=self.get_headers(),
            )
            response.raise_for_status()
            profile_id = response.json()["id"]["id"]
            logger.info(f"Created device profile '{name}' (ID: {profile_id}).")
            return profile_id
        except Exception as e:
            logger.error(f"Failed to create device profile '{name}': {e}")
            return None

    def get_dashboard_id(self, title: str) -> Optional[str]:
        try:
            response = httpx.get(
                f"{self.base_url}/api/tenant/dashboards",
                params={"pageSize": 10, "page": 0, "textSearch": title},
                headers=self.get_headers(),
            )
            response.raise_for_status()
            data = response.json()
            for dashboard in data["data"]:
                if dashboard["title"] == title:
                    return dashboard["id"]["id"]
        except Exception as e:
            logger.error(f"Error checking dashboard {title}: {e}")
        return None

    def create_dashboard(self, title: str, configuration: Dict[str, Any]):
        dashboard_id = self.get_dashboard_id(title)
        
        payload = {
            "title": title,
            "configuration": configuration
        }
        
        if dashboard_id:
            logger.info(f"Dashboard '{title}' already exists. Updating...")
            payload["id"] = {"id": dashboard_id, "entityType": "DASHBOARD"}
        else:
            logger.info(f"Creating dashboard '{title}'...")

        try:
            response = httpx.post(
                f"{self.base_url}/api/dashboard",
                json=payload,
                headers=self.get_headers(),
            )
            response.raise_for_status()
            dashboard_id = response.json()["id"]["id"]
            logger.info(f"Saved dashboard '{title}' (ID: {dashboard_id}).")
            return dashboard_id
        except Exception as e:
            logger.error(f"Failed to save dashboard '{title}': {e}")
            return None

    def get_rule_chain_id(self, name: str) -> Optional[str]:
        try:
            response = httpx.get(
                f"{self.base_url}/api/ruleChains",
                params={"pageSize": 10, "page": 0, "textSearch": name},
                headers=self.get_headers(),
            )
            response.raise_for_status()
            data = response.json()
            for rc in data["data"]:
                if rc["name"] == name:
                    return rc["id"]["id"]
        except Exception as e:
            logger.error(f"Error checking rule chain {name}: {e}")
        return None

    def create_rule_chain(self, name: str, metadata: Dict[str, Any]):
        rc_id = self.get_rule_chain_id(name)

        if not rc_id:
            logger.info(f"Creating rule chain '{name}'...")
            payload = {
                "name": name,
                "type": "CORE",
                "debugMode": True,  # Useful for demo
            }
            try:
                response = httpx.post(
                    f"{self.base_url}/api/ruleChain",
                    json=payload,
                    headers=self.get_headers(),
                )
                response.raise_for_status()
                rc_id = response.json()["id"]["id"]
                logger.info(f"Created rule chain '{name}' (ID: {rc_id}).")
            except Exception as e:
                logger.error(f"Failed to create rule chain '{name}': {e}")
                return None
        else:
            logger.info(
                f"Rule chain '{name}' already exists (ID: {rc_id}). Updating metadata..."
            )

        # Update Metadata
        metadata["ruleChainId"] = {"id": rc_id, "entityType": "RULE_CHAIN"}
        try:
            response = httpx.post(
                f"{self.base_url}/api/ruleChain/metadata",
                json=metadata,
                headers=self.get_headers(),
            )
            response.raise_for_status()
            logger.info(f"Updated metadata for rule chain '{name}'.")
            return rc_id
        except Exception as e:
            logger.error(f"Failed to update metadata for rule chain '{name}': {e}")
            return None

    def set_root_rule_chain(self, rule_chain_id: str):
        try:
            response = httpx.post(
                f"{self.base_url}/api/ruleChain/{rule_chain_id}/root",
                headers=self.get_headers(),
            )
            response.raise_for_status()
            logger.info(f"Set rule chain {rule_chain_id} as root.")
        except Exception as e:
            logger.error(f"Failed to set root rule chain: {e}")

    def get_notification_target_id(self, name: str) -> Optional[str]:
        try:
            response = httpx.get(
                f"{self.base_url}/api/notification/targets",
                params={"pageSize": 100, "page": 0, "textSearch": name},
                headers=self.get_headers(),
            )
            response.raise_for_status()
            data = response.json()
            for target in data["data"]:
                if target["name"] == name:
                    return target["id"]["id"]
        except Exception as e:
            logger.error(f"Error checking notification target {name}: {e}")
        return None

    def create_notification_template(self, name: str, config: Dict[str, Any]):
        # Check if exists
        try:
            response = httpx.get(
                f"{self.base_url}/api/notification/templates",
                params={"pageSize": 100, "page": 0, "textSearch": name},
                headers=self.get_headers(),
            )
            response.raise_for_status()
            data = response.json()
            for template in data["data"]:
                if template["name"] == name:
                    logger.info(f"Notification template '{name}' already exists.")
                    return template["id"]["id"]
        except Exception as e:
            logger.error(f"Error checking notification template {name}: {e}")

        logger.info(f"Creating notification template '{name}'...")
        payload = {
            "name": name,
            "notificationType": "ALARM",
            "configuration": config
        }
        try:
            response = httpx.post(
                f"{self.base_url}/api/notification/template",
                json=payload,
                headers=self.get_headers(),
            )
            response.raise_for_status()
            template_id = response.json()["id"]["id"]
            logger.info(f"Created notification template '{name}' (ID: {template_id}).")
            return template_id
        except Exception as e:
            logger.error(f"Failed to create notification template '{name}': {e}")
            return None

    def create_notification_rule(self, name: str, template_id: str, target_id: str):
        # Check if exists
        try:
            response = httpx.get(
                f"{self.base_url}/api/notification/rules",
                params={"pageSize": 100, "page": 0, "textSearch": name},
                headers=self.get_headers(),
            )
            response.raise_for_status()
            data = response.json()
            for rule in data["data"]:
                if rule["name"] == name:
                    logger.info(f"Notification rule '{name}' already exists.")
                    return rule["id"]["id"]
        except Exception as e:
            logger.error(f"Error checking notification rule {name}: {e}")

        logger.info(f"Creating notification rule '{name}'...")
        payload = {
            "name": name,
            "enabled": True,
            "templateId": {"id": template_id, "entityType": "NOTIFICATION_TEMPLATE"},
            "triggerType": "ALARM",
            "triggerConfig": {
                "triggerType": "ALARM",
                "alarmSeverities": ["CRITICAL"],
                "notifyOn": ["CREATED"],
                "clearRule": None
            },
            "recipientsConfig": {
                "triggerType": "ALARM",
                "escalationTable": {
                    "0": [target_id]
                }
            }
        }
        try:
            response = httpx.post(
                f"{self.base_url}/api/notification/rule",
                json=payload,
                headers=self.get_headers(),
            )
            response.raise_for_status()
            rule_id = response.json()["id"]["id"]
            logger.info(f"Created notification rule '{name}' (ID: {rule_id}).")
            return rule_id
        except Exception as e:
            logger.error(f"Failed to create notification rule '{name}': {e}")
            return None


def main():
    setup = ThingsBoardSetup()
    setup.authenticate()

    # 1. Create Device Profiles
    profiles = ["Plumbing", "HVAC", "Electrical"]
    for p in profiles:
        setup.create_device_profile(p, f"Profile for {p} systems")

    # 2. Create Dashboards
    # We will define a simple configuration for now.
    # A real dashboard config is very large.
    
    # Alarm Triage Dashboard
    triage_config = {
        "description": "Alarm Triage Dashboard",
        "widgets": {},  # We would populate this with widget JSON
        "states": {"default": {"name": "Default", "layouts": {"main": {"widgets": {}}}}}
    }
    setup.create_dashboard("Alarm Triage", triage_config)

    # Alert Detail Dashboard
    detail_config = {
        "description": "Alert Detail Dashboard",
        "widgets": {},
        "states": {"default": {"name": "Default", "layouts": {"main": {"widgets": {}}}}}
    }
    setup.create_dashboard("Alert Detail", detail_config)

    # 3. Create PDM Root Rule Chain
    # Nodes
    nodes = [
        {
            "type": "org.thingsboard.rule.engine.flow.TbMsgTypeSwitchNode",
            "name": "Message Type Switch",
            "debugMode": True,
            "configuration": {"version": 0},
            "additionalInfo": {"layoutX": 347, "layoutY": 149},
        },
        {
            "type": "org.thingsboard.rule.engine.telemetry.TbMsgAttributesNode",
            "name": "Save Attributes",
            "debugMode": True,
            "configuration": {"scope": "SERVER_SCOPE", "notifyDevice": False},
            "additionalInfo": {"layoutX": 828, "layoutY": 52},
        },
        {
            "type": "org.thingsboard.rule.engine.telemetry.TbMsgTimeseriesNode",
            "name": "Save Timeseries",
            "debugMode": True,
            "configuration": {"defaultTTL": 0},
            "additionalInfo": {"layoutX": 825, "layoutY": 157},
        },
        {
            "type": "org.thingsboard.rule.engine.filter.TbJsFilterNode",
            "name": "RPC Switch",
            "debugMode": True,
            "configuration": {"jsScript": "return msg.method === 'startDemo';"},
            "additionalInfo": {"layoutX": 825, "layoutY": 266},
        },
        {
            "type": "org.thingsboard.rule.engine.rest.TbRestApiCallNode",
            "name": "Start Demo",
            "debugMode": True,
            "configuration": {
                "restEndpointUrlPattern": "http://synthetic-generator:8000/demo/start",
                "requestMethod": "POST",
                "headers": {"Content-Type": "application/json"},
                "useSimpleClient": True,
                "ignoreRequestBody": True,
            },
            "additionalInfo": {"layoutX": 1114, "layoutY": 266},
        },
    ]

    # Connections
    # We need to assign indices to nodes based on their order in the list
    # 0: Switch, 1: Attr, 2: TS, 3: RPC, 4: REST
    connections = [
        {"fromIndex": 0, "toIndex": 1, "type": "POST_ATTRIBUTES_REQUEST"},
        {"fromIndex": 0, "toIndex": 2, "type": "POST_TELEMETRY_REQUEST"},
        {"fromIndex": 0, "toIndex": 3, "type": "RPC_CALL_FROM_SERVER_TO_DEVICE"},
        {"fromIndex": 3, "toIndex": 4, "type": "True"},
    ]

    rule_chain_metadata = {
        "firstNodeIndex": 0,
        "nodes": nodes,
        "connections": connections,
    }

    rc_id = setup.create_rule_chain("PDM Root Rule Chain", rule_chain_metadata)
    if rc_id:
        setup.set_root_rule_chain(rc_id)

    # 4. Configure Notifications (TB6)
    logger.info("Configuring notifications...")
    target_id = setup.get_notification_target_id("Tenant administrators")
    if target_id:
        # Create Template
        template_config = {
            "deliveryMethodsTemplates": {
                "MOBILE_APP": {
                    "method": "MOBILE_APP",
                    "enabled": True,
                    "body": "CRITICAL: ${alarmType} on ${alarmOriginatorName}",
                    "subject": "Critical Alarm",
                    "additionalConfig": {
                        "icon": {"enabled": True, "icon": "warning", "color": "#e91a1a"},
                        "actionButtonConfig": {
                            "enabled": True,
                            "text": "View Alarm",
                            "linkType": "LINK",
                            "link": "/alarms/${alarmId}",
                        },
                    },
                },
                "WEB": {
                    "method": "WEB",
                    "enabled": True,
                    "body": "CRITICAL: ${alarmType} on ${alarmOriginatorName}",
                    "subject": "Critical Alarm",
                    "additionalConfig": {
                        "icon": {"enabled": True, "icon": "warning", "color": "#e91a1a"},
                        "actionButtonConfig": {
                            "enabled": True,
                            "text": "View Alarm",
                            "linkType": "LINK",
                            "link": "/alarms/${alarmId}",
                        },
                    },
                },
            }
        }
        template_id = setup.create_notification_template("Critical Alarm Mobile", template_config)
        
        if template_id:
            # Create Rule
            setup.create_notification_rule("Critical Alarm Rule", template_id, target_id)
    else:
        logger.error("Could not find 'Tenant administrators' notification target.")


if __name__ == "__main__":
    main()
