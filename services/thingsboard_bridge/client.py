import logging
import time
from typing import Any, Dict, Optional

import httpx

from services.thingsboard_bridge.config import Config

logger = logging.getLogger(__name__)


class ThingsBoardClient:
    def __init__(self):
        self.base_url = Config.THINGSBOARD_URL.rstrip("/")
        self.username = Config.THINGSBOARD_USERNAME
        self.password = Config.THINGSBOARD_PASSWORD
        self.token = None
        self.token_expires_at = 0
        self.device_token_cache: Dict[str, str] = {}  # sensor_id -> device_access_token
        self.device_id_cache: Dict[str, str] = {}  # sensor_id -> device_id

    def _get_headers(self) -> Dict[str, str]:
        self._ensure_token()
        return {
            "Content-Type": "application/json",
            "X-Authorization": f"Bearer {self.token}",
        }

    def _ensure_token(self):
        if self.token and time.time() < self.token_expires_at - 60:
            return

        logger.info("Authenticating with ThingsBoard...")
        try:
            response = httpx.post(
                f"{self.base_url}/api/auth/login",
                json={"username": self.username, "password": self.password},
            )
            response.raise_for_status()
            data = response.json()
            self.token = data["token"]
            # JWT expiration is usually in the token, but let's assume a safe default
            # or parse it if needed. For simplicity, refresh every 10 minutes or rely
            # on 401 retry (not implemented here yet).
            # ThingsBoard default is usually longer.
            self.token_expires_at = time.time() + 600
        except Exception as e:
            logger.error(f"Failed to authenticate with ThingsBoard: {e}")
            raise

    def get_or_create_device(
        self,
        sensor_id: str,
        system: str,
        floor: Optional[int] = None,
        location: Optional[str] = None,
    ) -> str:
        """
        Ensures device exists and returns its Access Token (credentials).
        """
        if sensor_id in self.device_token_cache:
            return self.device_token_cache[sensor_id]

        # 1. Check if device exists
        device_id = self._get_device_id_by_name(sensor_id)

        if not device_id:
            # 2. Create device
            device_id = self._create_device(sensor_id, system, floor, location)

        self.device_id_cache[sensor_id] = device_id

        # 3. Get credentials
        access_token = self._get_device_credentials(device_id)
        self.device_token_cache[sensor_id] = access_token

        return access_token

    def _get_device_id_by_name(self, name: str) -> Optional[str]:
        try:
            response = httpx.get(
                f"{self.base_url}/api/tenant/devices",
                params={"deviceName": name},
                headers=self._get_headers(),
            )
            if response.status_code == 404:
                return None
            response.raise_for_status()
            data = response.json()
            return data["id"]["id"]
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return None
            logger.error(f"Error getting device by name {name}: {e}")
            return None

    def _create_device(
        self, name: str, system: str, floor: Optional[int], location: Optional[str]
    ) -> str:
        logger.info(f"Creating new device: {name}")
        payload = {
            "name": name,
            "type": system,
            "label": f"{system} sensor",
            "additionalInfo": {"description": f"Sensor in {location} on floor {floor}"},
        }
        response = httpx.post(
            f"{self.base_url}/api/device",
            json=payload,
            headers=self._get_headers(),
        )
        response.raise_for_status()
        data = response.json()
        device_id = data["id"]["id"]

        # Save attributes
        attributes = {"system": system, "floor": floor, "location": location}
        # Filter None values
        attributes = {k: v for k, v in attributes.items() if v is not None}

        if attributes:
            self.save_device_attributes(device_id, attributes)

        return device_id

    def _get_device_credentials(self, device_id: str) -> str:
        response = httpx.get(
            f"{self.base_url}/api/device/{device_id}/credentials",
            headers=self._get_headers(),
        )
        response.raise_for_status()
        data = response.json()
        return data["credentialsId"]

    def post_telemetry(self, sensor_id: str, timestamp_ms: int, value: float):
        # We need the access token for the telemetry API
        # We assume get_or_create_device was called before, or we call it now
        # (but we need metadata for create). If we don't have metadata here,
        # we might fail to create properly. However, for telemetry stream,
        # we might not have full metadata.
        # Strategy: Try to get from cache. If not, we can't create fully,
        # but maybe we can just fail or try to fetch from DB?
        # For now, let's assume the bridge will fetch metadata from DB if needed,
        # or we just pass what we have.

        token = self.device_token_cache.get(sensor_id)
        if not token:
            # If we don't have the token, we can't post telemetry via the device API
            # easily without looking it up. But looking it up requires Admin API.
            # Let's assume the main loop handles ensuring the device exists.
            logger.warning(f"No token found for {sensor_id}, skipping telemetry.")
            return

        payload = {"ts": timestamp_ms, "values": {"value": value}}

        try:
            response = httpx.post(
                f"{self.base_url}/api/v1/{token}/telemetry",
                json=payload,
            )
            response.raise_for_status()
        except Exception as e:
            logger.error(f"Failed to post telemetry for {sensor_id}: {e}")

    def create_alarm(
        self,
        sensor_id: str,
        alarm_type: str,
        severity: str,
        status: str,
        details: Dict[str, Any],
    ):
        device_id = self.device_id_cache.get(sensor_id)
        if not device_id:
            # Try to find it
            device_id = self._get_device_id_by_name(sensor_id)
            if not device_id:
                logger.error(f"Cannot create alarm for unknown device {sensor_id}")
                return
            self.device_id_cache[sensor_id] = device_id

        # Map status to ThingsBoard actions if needed, but TB API creates alarm.
        # POST /api/alarm
        # Payload needs originator.

        payload = {
            "originator": {"entityType": "DEVICE", "id": device_id},
            "type": alarm_type,
            "severity": severity,
            "status": status,
            "details": details,
            "propagate": True,
        }

        try:
            response = httpx.post(
                f"{self.base_url}/api/alarm",
                json=payload,
                headers=self._get_headers(),
            )
            response.raise_for_status()
            logger.info(
                f"Created/Updated alarm for {sensor_id}: {alarm_type} {severity}"
            )
        except Exception as e:
            logger.error(f"Failed to create alarm for {sensor_id}: {e}")

    def save_device_attributes(self, device_id: str, attributes: Dict[str, Any]):
        try:
            response = httpx.post(
                f"{self.base_url}/api/plugins/telemetry/DEVICE/{device_id}/attributes/SERVER_SCOPE",
                json=attributes,
                headers=self._get_headers(),
            )
            response.raise_for_status()
        except Exception as e:
            logger.error(f"Failed to save attributes for device {device_id}: {e}")

    def save_device_attributes_by_name(self, sensor_id: str, attributes: Dict[str, Any]):
        device_id = self.device_id_cache.get(sensor_id)
        if not device_id:
            device_id = self._get_device_id_by_name(sensor_id)
            if not device_id:
                logger.error(f"Cannot save attributes for unknown device {sensor_id}")
                return
            self.device_id_cache[sensor_id] = device_id

        self.save_device_attributes(device_id, attributes)
