"""Health & Public Config Endpoints — Green Corridor (Healthcare)."""

from __future__ import annotations

from fastapi import APIRouter

from ..core.config import settings, validate_startup_config
from ..models.schemas import HealthOut
from ..services.camera_vision_service import camera_vision_service

router = APIRouter(prefix="/api/v1", tags=["health"])


@router.get("/health", response_model=HealthOut)
async def health() -> HealthOut:
    cfg = validate_startup_config(settings)
    cam = camera_vision_service.get_health_summary()
    return HealthOut(
        status="ok",
        environment=cfg["app_env"],
        supabase_configured=cfg["supabase_configured"],
        admin_configured=cfg["admin_configured"],
        database_configured=cfg["database_configured"],
        osrm_configured=cfg["osrm_configured"],
        details={
            "eta_planning_speed_kmh": cfg["eta_planning_speed_kmh"],
            "camera_service": cam["status"],
            "camera_discovered_videos": cam["discovered_videos"],
            "camera_workers_active": cam["active_workers"],
            "camera_workers_total": cam["total_workers"],
            "external_services_ready": cfg["supabase_configured"] and cfg["osrm_configured"],
            "municipal_signals": "not_connected",
        },
    )


@router.get("/public-config")
async def public_config() -> dict:
    """Only public browser-safe configuration; never exposes service-role or DB credentials."""
    return {
        "city": "Bengaluru",
        "eta_planning_speed_kmh": settings.eta_planning_speed_kmh,
        "supabase_configured": settings.supabase_configured,
    }
