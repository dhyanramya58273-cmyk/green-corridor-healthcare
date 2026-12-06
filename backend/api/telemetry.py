"""Secure GPS Telemetry Endpoints — Green Corridor (Healthcare)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..core import security
from ..core.exceptions import AppError
from ..core.security import get_current_token, require_driver
from ..models.enums import WsEventType
from ..models.schemas import AuthUserOut, GpsSourceStatusOut, GpsTelemetryIn, GpsTelemetryOut
from ..services import gps_service, supabase_service
from ..services.mission_service import mission_coordinator
from ..websocket.connection_manager import ws_manager

router = APIRouter(prefix="/api/v1/telemetry", tags=["telemetry"])


@router.post("/gps", response_model=GpsTelemetryOut)
async def ingest_gps(
    payload: GpsTelemetryIn,
    user: AuthUserOut = Depends(require_driver),
    token: str = Depends(get_current_token),
) -> GpsTelemetryOut:
    amb_id = user.assigned_ambulance_id
    mission_coordinator.register_ambulance_context(user)
    telemetry = gps_service.process_gps_telemetry(amb_id, payload)

    active_mission = mission_coordinator.get_active_mission_for_driver(user)

    # Persist latest location & telemetry history to Supabase under user RLS before broadcasting
    if security._test_token_resolver is None:
        vll_res = await supabase_service.postgrest_insert(
            "vehicle_latest_location",
            {
                "ambulance_id": amb_id,
                "latitude": telemetry.latitude,
                "longitude": telemetry.longitude,
                "speed_kmh": telemetry.speed_kmh,
                "heading": telemetry.heading,
                "accuracy_m": telemetry.accuracy_m,
                "gps_source": telemetry.gps_source.value,
                "gps_state": telemetry.gps_state.value,
                "recorded_at": telemetry.recorded_at.isoformat(),
            },
            access_token=token,
            upsert=True,
        )
        if not vll_res:
            raise AppError(503, "DATABASE_WRITE_FAILED", "Unable to save GPS location to database.")

        await supabase_service.postgrest_insert(
            "gps_telemetry",
            {
                "ambulance_id": amb_id,
                "mission_id": active_mission.id if active_mission else None,
                "latitude": telemetry.latitude,
                "longitude": telemetry.longitude,
                "speed_kmh": telemetry.speed_kmh,
                "heading": telemetry.heading,
                "accuracy_m": telemetry.accuracy_m,
                "gps_source": telemetry.gps_source.value,
                "recorded_at": telemetry.recorded_at.isoformat(),
            },
            access_token=token,
        )

    if active_mission:
        await ws_manager.broadcast_event(
            event_type=WsEventType.LOCATION_UPDATED,
            organization_id=user.organization_id,
            ambulance_id=amb_id,
            mission_id=active_mission.id,
            revision=active_mission.revision,
            payload=telemetry.model_dump(mode="json"),
            driver_id=user.id,
            mission_stage=active_mission.mission_stage.value,
            emergency_priority=active_mission.emergency_priority.value,
            hospital_id=active_mission.destination_hospital_id,
        )
        updated_mission = await mission_coordinator.refresh_active_route(amb_id)
        if updated_mission and updated_mission.route:
            await ws_manager.broadcast_event(
                event_type=WsEventType.ROUTE_UPDATED,
                organization_id=user.organization_id,
                ambulance_id=amb_id,
                mission_id=updated_mission.id,
                revision=updated_mission.revision,
                payload=updated_mission.model_dump(mode="json"),
                driver_id=user.id,
                mission_stage=updated_mission.mission_stage.value,
                emergency_priority=updated_mission.emergency_priority.value,
            )

    return telemetry


@router.get("/gps/me", response_model=GpsTelemetryOut)
async def get_my_latest_gps(user: AuthUserOut = Depends(require_driver)) -> GpsTelemetryOut:
    amb_id = user.assigned_ambulance_id
    latest = gps_service.get_latest_gps(amb_id)
    if not latest:
        raise AppError(404, "GPS_UNAVAILABLE", "No GPS telemetry available for this ambulance.")
    return latest


@router.get("/gps/status", response_model=GpsSourceStatusOut)
async def get_my_gps_status(user: AuthUserOut = Depends(require_driver)) -> GpsSourceStatusOut:
    if user.assigned_gps_device_id:
        gps_service.register_ambulance_device(user.assigned_ambulance_id, user.assigned_gps_device_id)
    return gps_service.get_gps_source_status(user.assigned_ambulance_id)
