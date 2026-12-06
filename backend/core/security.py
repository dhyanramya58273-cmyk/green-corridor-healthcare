"""Authentication, RBAC, and Rate Limiting — Green Corridor (Healthcare)."""

from __future__ import annotations

import ipaddress
import logging
import time
from collections import defaultdict, deque
from typing import Callable, Deque, Dict, Optional

from fastapi import Depends, Header, Request

from ..core.config import settings
from ..core.exceptions import AppError
from ..models.enums import UserRole
from ..models.schemas import AuthUserOut
from ..services import gps_service, hospital_directory, supabase_service
from ..services.device_service import RegisteredGpsDevice, device_registry

logger = logging.getLogger("green_corridor.auth")


class InMemoryRateLimiter:
    def __init__(self, max_attempts: int, window_sec: int) -> None:
        self.max_attempts = max_attempts
        self.window_sec = window_sec
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        dq = self._hits[key]
        while dq and (now - dq[0]) > self.window_sec:
            dq.popleft()
        if len(dq) >= self.max_attempts:
            raise AppError(429, "RATE_LIMITED", "Too many login attempts. Please wait a moment.")
        dq.append(now)

    def reset(self) -> None:
        self._hits.clear()


auth_rate_limiter = InMemoryRateLimiter(
    max_attempts=settings.auth_rate_limit_max,
    window_sec=settings.auth_rate_limit_window_sec,
)

# Optional test hook for isolated unit/integration tests without live Supabase passwords
_test_token_resolver: Optional[Callable[[str], Optional[AuthUserOut]]] = None


def set_test_token_resolver(resolver: Optional[Callable[[str], Optional[AuthUserOut]]]) -> None:
    global _test_token_resolver
    _test_token_resolver = resolver


async def resolve_user_from_token(
    token: str,
    known_user_id: Optional[str] = None,
) -> AuthUserOut:
    if not token:
        raise AppError(401, "UNAUTHORIZED", "Authentication token is required.")

    if _test_token_resolver is not None:
        user = _test_token_resolver(token)
        if user is None:
            raise AppError(401, "INVALID_TOKEN", "Session expired or invalid.")
        return user

    user_id = known_user_id
    if not user_id:
        auth_user = await supabase_service.get_auth_user(token)
        user_id = auth_user.get("id")
        if not user_id:
            raise AppError(401, "INVALID_TOKEN", "Invalid authentication token.")

    db_info = await supabase_service.fetch_user_profile_and_assignment(user_id, token)
    profile = db_info["profile"]

    if not profile.get("is_active", False):
        logger.warning("account_disabled user_id=%s staff_id=%s", user_id, profile.get("staff_id"))
        raise AppError(403, "ACCOUNT_DISABLED", "This account has been disabled.")

    role_raw = profile.get("role")
    try:
        role = UserRole(role_raw)
    except ValueError as exc:
        logger.warning("invalid_role user_id=%s role=%s", user_id, role_raw)
        raise AppError(403, "INVALID_ROLE", "Account role is not authorized.") from exc

    assignment = db_info.get("assignment") or {}
    amb = db_info.get("ambulance") or assignment.get("ambulances") or {}
    if isinstance(amb, list):
        amb = amb[0] if amb else {}

    assigned_amb_id = amb.get("id") or assignment.get("ambulance_id")
    gps_dev_id = amb.get("gps_device_id")
    if assigned_amb_id and gps_dev_id:
        gps_service.register_ambulance_device(str(assigned_amb_id), str(gps_dev_id))
        if not device_registry.get_device(str(gps_dev_id)):
            device_registry.register_device(
                RegisteredGpsDevice(
                    device_id=str(gps_dev_id),
                    ambulance_id=str(assigned_amb_id),
                    ambulance_code=str(amb.get("ambulance_code") or assigned_amb_id),
                    vehicle_registration=str(amb.get("vehicle_registration") or ""),
                    organization_id=str(profile.get("organization_id") or "BLR-HEALTH-01"),
                )
            )

    hosp_assign = db_info.get("hospital_assignment") or {}
    assigned_hosp_id = hosp_assign.get("hospital_id")
    assigned_hosp = hospital_directory.get_hospital(assigned_hosp_id) if assigned_hosp_id else None

    return AuthUserOut(
        id=str(user_id),
        staff_id=str(profile.get("staff_id") or ""),
        full_name=str(profile.get("full_name") or ""),
        role=role,
        organization_id=str(profile.get("organization_id") or "BLR-HEALTH-01"),
        assigned_ambulance_id=str(assigned_amb_id) if assigned_amb_id else None,
        assigned_ambulance_code=amb.get("ambulance_code"),
        assigned_registration=amb.get("vehicle_registration"),
        assigned_gps_device_id=str(gps_dev_id) if gps_dev_id else None,
        assigned_hospital_id=str(assigned_hosp_id) if assigned_hosp_id else None,
        assigned_hospital_name=assigned_hosp.hospital_name if assigned_hosp else None,
    )


async def get_current_token(authorization: Optional[str] = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise AppError(401, "UNAUTHORIZED", "Missing or invalid Authorization header.")
    return authorization[7:].strip()


async def get_current_user(token: str = Depends(get_current_token)) -> AuthUserOut:
    return await resolve_user_from_token(token)


async def require_driver(user: AuthUserOut = Depends(get_current_user)) -> AuthUserOut:
    if user.role != UserRole.DRIVER:
        raise AppError(403, "FORBIDDEN", "Driver role required.")
    if not user.assigned_ambulance_id:
        raise AppError(403, "AMBULANCE_NOT_ASSIGNED", "Ambulance not assigned.")
    return user


async def require_officer(user: AuthUserOut = Depends(get_current_user)) -> AuthUserOut:
    if user.role != UserRole.OFFICER:
        raise AppError(403, "FORBIDDEN", "Traffic Officer role required.")
    return user


async def require_hospital_staff(user: AuthUserOut = Depends(get_current_user)) -> AuthUserOut:
    if user.role != UserRole.HOSPITAL_STAFF:
        raise AppError(403, "FORBIDDEN", "Hospital Staff role required.")
    if not user.assigned_hospital_id:
        raise AppError(403, "HOSPITAL_NOT_ASSIGNED", "No hospital assigned to this staff account.")
    return user


def _valid_ip(raw: str) -> Optional[str]:
    cand = raw.strip()
    if not cand:
        return None
    try:
        ipaddress.ip_address(cand)
        return cand
    except ValueError:
        return None


def get_client_ip(request: Request) -> str:
    """
    Resolve client IP safely for rate limiting.
    - Direct requests (including direct localhost when TRUSTED_PROXY_IPS is empty)
      ignore X-Forwarded-For and CF-Connecting-IP completely.
    - When the direct TCP peer is in TRUSTED_PROXY_IPS:
      - Trust CF-Connecting-IP only if CF-Ray is also present (Cloudflare edge).
      - Otherwise inspect X-Forwarded-For from right to left (closest untrusted hop)
        so client-prepended spoofed left-side IPs cannot bypass rate limiting.
    """
    peer_ip = request.client.host if request.client and request.client.host else "unknown"
    if peer_ip in settings.trusted_proxy_ips:
        if request.headers.get("cf-ray"):
            cf_ip = _valid_ip(request.headers.get("cf-connecting-ip", ""))
            if cf_ip:
                return cf_ip
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            for part in reversed(fwd.split(",")):
                parsed = _valid_ip(part)
                if parsed and parsed not in settings.trusted_proxy_ips:
                    return parsed
    return peer_ip
