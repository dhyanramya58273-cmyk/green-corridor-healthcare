"""Authentication & Session Endpoints — Green Corridor (Healthcare)."""

from __future__ import annotations

import logging
import time
from typing import Optional
from fastapi import APIRouter, Depends, Header, Request

from ..core.exceptions import AppError
from ..core.security import (
    auth_rate_limiter,
    get_client_ip,
    get_current_user,
    resolve_user_from_token,
)
from ..models.schemas import (
    AuthSessionOut,
    AuthUserOut,
    LoginRequest,
    RefreshTokenRequest,
)
from ..services import supabase_service
from ..services.mission_service import mission_coordinator

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
logger = logging.getLogger("green_corridor.auth")


@router.post("/login", response_model=AuthSessionOut)
async def login(payload: LoginRequest, request: Request) -> AuthSessionOut:
    t_total = time.perf_counter()
    client_ip = get_client_ip(request)
    auth_rate_limiter.check(f"{client_ip}:{payload.staff_id.lower()}")

    session_data = await supabase_service.sign_in_with_password(
        payload.staff_id, payload.password
    )
    access_token = session_data.get("access_token")
    if not access_token:
        raise AppError(401, "AUTH_FAILED", "Authentication failed.")

    known_user_id = (session_data.get("user") or {}).get("id")
    user = await resolve_user_from_token(access_token, known_user_id=known_user_id)

    if user.role == "HOSPITAL_STAFF" or getattr(user.role, "value", "") == "HOSPITAL_STAFF":
        if not user.assigned_hospital_id:
            raise AppError(403, "HOSPITAL_NOT_ASSIGNED", "No hospital assigned to this staff account.")
        if not payload.hospital_id or payload.hospital_id != user.assigned_hospital_id:
            raise AppError(
                403,
                "HOSPITAL_MISMATCH",
                "Selected hospital does not match your assigned hospital.",
            )

    mission_coordinator.register_ambulance_context(user)

    logger.info(
        "[auth_timing] stage=login_complete staff_id=%s role=%s total_ms=%s",
        user.staff_id,
        user.role.value,
        round((time.perf_counter() - t_total) * 1000),
    )

    return AuthSessionOut(
        access_token=access_token,
        refresh_token=session_data.get("refresh_token"),
        expires_in=session_data.get("expires_in"),
        user=user,
    )


@router.post("/refresh", response_model=AuthSessionOut)
async def refresh(payload: RefreshTokenRequest) -> AuthSessionOut:
    session_data = await supabase_service.refresh_session(payload.refresh_token)
    access_token = session_data.get("access_token")
    if not access_token:
        raise AppError(401, "SESSION_EXPIRED", "Session expired.")

    known_user_id = (session_data.get("user") or {}).get("id")
    user = await resolve_user_from_token(access_token, known_user_id=known_user_id)

    if user.role == "HOSPITAL_STAFF" or getattr(user.role, "value", "") == "HOSPITAL_STAFF":
        if not user.assigned_hospital_id:
            raise AppError(403, "HOSPITAL_NOT_ASSIGNED", "No hospital assigned to this staff account.")
        if not payload.hospital_id or payload.hospital_id != user.assigned_hospital_id:
            raise AppError(
                403,
                "HOSPITAL_MISMATCH",
                "Selected hospital does not match your assigned hospital.",
            )

    mission_coordinator.register_ambulance_context(user)

    return AuthSessionOut(
        access_token=access_token,
        refresh_token=session_data.get("refresh_token"),
        expires_in=session_data.get("expires_in"),
        user=user,
    )


@router.post("/logout")
async def logout(authorization: Optional[str] = Header(default=None)) -> dict:
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
        await supabase_service.sign_out(token)
    return {"ok": True}


@router.get("/me", response_model=AuthUserOut)
async def me(user: AuthUserOut = Depends(get_current_user)) -> AuthUserOut:
    mission_coordinator.register_ambulance_context(user)
    return user
