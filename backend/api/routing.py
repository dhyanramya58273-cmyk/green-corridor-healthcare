"""Road Routing & ETA Preview Endpoints — Green Corridor (Healthcare)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..core.exceptions import AppError
from ..core.security import require_driver
from ..models.enums import GpsState
from ..models.schemas import AuthUserOut, RoutePreviewOut, RoutePreviewRequest
from ..services import eta_service, gps_service, hospital_directory, routing_service

router = APIRouter(prefix="/api/v1/routing", tags=["routing"])


@router.post("/preview", response_model=RoutePreviewOut)
async def preview_hospital_route(
    payload: RoutePreviewRequest,
    user: AuthUserOut = Depends(require_driver),
) -> RoutePreviewOut:
    """
    Private driver-only route preview before emergency activation or before Stage 2.
    Does NOT activate an emergency and does NOT notify or publish to the officer dashboard.
    """
    hosp = hospital_directory.get_hospital(payload.hospital_id)
    if not hosp:
        raise AppError(404, "HOSPITAL_NOT_FOUND", "Selected hospital not found.")

    osrm_res = await routing_service.fetch_osrm_road_route(
        payload.origin_lat, payload.origin_lng, hosp.latitude, hosp.longitude
    )

    amb_id = user.assigned_ambulance_id
    latest = gps_service.get_latest_gps(amb_id) if amb_id else None
    gps_state = latest.gps_state if latest else GpsState.UNAVAILABLE
    actual_speed = latest.speed_kmh if latest else None
    smoothed = gps_service.get_smoothed_moving_speed(amb_id) if amb_id else None

    eta = eta_service.calculate_eta(
        osrm_res.distance_meters, actual_speed, gps_state, smoothed
    )

    return RoutePreviewOut(
        hospital_id=hosp.id,
        hospital_name=hosp.hospital_name,
        distance_meters=osrm_res.distance_meters,
        distance_km=round(osrm_res.distance_meters / 1000.0, 2),
        eta_minutes=eta.eta_minutes,
        eta_label=eta.eta_label,
        actual_speed_kmh=eta.actual_speed_kmh,
        actual_speed_display=eta.actual_speed_display,
        coordinates=osrm_res.coordinates,
    )
