"""Dedicated GPS Device Authentication (HMAC-SHA256 v2) & Registry Service."""

from __future__ import annotations

import hashlib
import hmac
import logging
from dataclasses import dataclass
from typing import Dict, Optional

from ..core.config import settings
from ..core.exceptions import AppError
from ..models.schemas import DeviceTelemetryIn

logger = logging.getLogger("green_corridor.devices")


@dataclass
class RegisteredGpsDevice:
    device_id: str
    ambulance_id: str
    ambulance_code: str
    vehicle_registration: str
    organization_id: str = "BLR-HEALTH-01"
    is_active: bool = True
    firmware_version: Optional[str] = None


class GpsDeviceRegistry:
    """
    Manages registered dedicated GPS devices, HMAC v2 canonical signing,
    per-device monotonic replay protection, and revocation.
    """

    def __init__(self) -> None:
        self._devices: Dict[str, RegisteredGpsDevice] = {}
        self._last_sequence: Dict[str, int] = {}
        self._test_secrets: Optional[Dict[str, str]] = None

    def set_test_secrets(self, secrets: Optional[Dict[str, str]]) -> None:
        self._test_secrets = secrets

    def register_device(self, dev: RegisteredGpsDevice) -> None:
        self._devices[dev.device_id] = dev

    def revoke_device(self, device_id: str) -> None:
        if device_id in self._devices:
            self._devices[device_id].is_active = False

    def get_device(self, device_id: str) -> Optional[RegisteredGpsDevice]:
        return self._devices.get(device_id)

    def _get_secret(self, device_id: str) -> Optional[str]:
        if self._test_secrets is not None:
            return self._test_secrets.get(device_id)
        return settings.gps_device_secrets.get(device_id)

    @staticmethod
    def build_canonical_string(payload: DeviceTelemetryIn) -> str:
        spd = f"{payload.speed_kmh:.1f}" if payload.speed_kmh is not None else "NA"
        hdg = f"{payload.heading:.1f}" if payload.heading is not None else "NA"
        fix = 1 if payload.fix_valid else 0
        ts = payload.recorded_at.isoformat()
        base = (
            f"{payload.device_id}|{payload.latitude:.6f}|{payload.longitude:.6f}"
            f"|{spd}|{hdg}|{fix}|{ts}|{payload.sequence_number}"
        )
        return f"{base}|SIM" if payload.is_simulated else base

    @classmethod
    def compute_hmac_v2(cls, payload: DeviceTelemetryIn, secret: str) -> str:
        canonical = cls.build_canonical_string(payload)
        return hmac.new(
            secret.encode("utf-8"),
            canonical.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def verify_and_authorize(
        self,
        payload: DeviceTelemetryIn,
        x_device_id: Optional[str],
        x_signature: Optional[str],
        x_signature_format: Optional[str],
    ) -> RegisteredGpsDevice:
        if not x_device_id or x_device_id != payload.device_id:
            raise AppError(401, "INVALID_DEVICE_HEADER", "Device ID header mismatch.")

        if (x_signature_format or "").strip().lower() != "v2":
            raise AppError(401, "SIGNATURE_FORMAT_REQUIRED", "HMAC v2 signature required.")

        if not x_signature:
            raise AppError(401, "MISSING_SIGNATURE", "Missing X-Signature header.")

        device = self._devices.get(payload.device_id)
        if not device:
            logger.warning("unknown_gps_device device_id=%s", payload.device_id)
            raise AppError(401, "UNKNOWN_DEVICE", "GPS device is not registered.")

        if not device.is_active:
            logger.warning("revoked_gps_device device_id=%s", payload.device_id)
            raise AppError(403, "DEVICE_REVOKED", "GPS device has been revoked.")

        secret = self._get_secret(payload.device_id)
        if not secret:
            logger.error("device_secret_missing device_id=%s", payload.device_id)
            raise AppError(401, "DEVICE_AUTH_UNAVAILABLE", "Device authentication secret is not configured.")

        expected = self.compute_hmac_v2(payload, secret)
        if not hmac.compare_digest(x_signature.strip().lower(), expected.lower()):
            logger.warning("invalid_device_hmac device_id=%s", payload.device_id)
            raise AppError(401, "INVALID_SIGNATURE", "Cryptographic signature verification failed.")

        # Replay protection: strictly increasing sequence_number per device
        last_seq = self._last_sequence.get(payload.device_id, 0)
        if payload.sequence_number <= last_seq:
            logger.warning("replay_detected device_id=%s seq=%s last=%s", payload.device_id, payload.sequence_number, last_seq)
            raise AppError(409, "REPLAY_DETECTED", "Duplicate or replayed sequence number rejected.")

        self._last_sequence[payload.device_id] = payload.sequence_number
        if payload.firmware_version:
            device.firmware_version = payload.firmware_version
        return device

    def reset_for_tests(self) -> None:
        self._devices.clear()
        self._last_sequence.clear()
        self._test_secrets = None


device_registry = GpsDeviceRegistry()
