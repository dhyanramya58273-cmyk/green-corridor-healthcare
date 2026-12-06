"""Dedicated Vehicle GPS Device Telemetry Endpoint — Phase 3."""

from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Header

from ..models.enums import WsEventType
from ..models.schemas import DeviceTelemetryIn, GpsTelemetryOut
from ..services import gps_service
from ..services.device_service import device_registry
from ..services.mission_service import mission_coordinator
from ..websocket.connection_manager import ws_manager

router = APIRouter(prefix="/api/v1/devices", tags=["devices"])


@router.post("/telemetry", response_model=GpsTelemetryOut)
async def ingest_device_telemetry(
    payload: DeviceTelemetryIn,
    x_device_id: Optional[str] = Header(default=None),
    x_signature: Optional[str] = Header(default=None),
    x_signature_format: Optional[str] = Header(default=None),
) -> GpsTelemetryOut:
    """
    HMAC-SHA256 v2 authenticated endpoint for dedicated ESP32 + GNSS trackers.
    Derives ambulance_id strictly from the registered device record.
    Provides vehicle telemetry only — never activates or alters emergency missions.
    """
    device = device_registry.verify_and_authorize(
        payload=payload,
        x_device_id=x_device_id,
        x_signature=x_signature,
        x_signature_format=x_signature_format,
    )

    telemetry, is_active_source = gps_service.process_device_telemetry(
        device.ambulance_id, payload
    )

    # Broadcast only when dedicated GPS is the selected authoritative source
    if is_active_source:
        active_list = [
            m
            for m in mission_coordinator.get_active_missions_for_org(device.organization_id)
            if m.ambulance_id == device.ambulance_id
        ]
        active_m = active_list[0] if active_list else None

        await ws_manager.broadcast_event(
            event_type=WsEventType.LOCATION_UPDATED,
            organization_id=device.organization_id,
            ambulance_id=device.ambulance_id,
            mission_id=active_m.id if active_m else None,
            revision=active_m.revision if active_m else 0,
            payload=telemetry.model_dump(mode="json"),
            driver_id=active_m.driver_id if active_m else None,
            mission_stage=active_m.mission_stage.value if active_m else None,
            emergency_priority=active_m.emergency_priority.value if active_m else None,
            hospital_id=active_m.destination_hospital_id if active_m else None,
        )

        if active_m:
            updated_m = await mission_coordinator.refresh_active_route(device.ambulance_id)
            if updated_m and updated_m.route:
                await ws_manager.broadcast_event(
                    event_type=WsEventType.ROUTE_UPDATED,
                    organization_id=device.organization_id,
                    ambulance_id=device.ambulance_id,
                    mission_id=updated_m.id,
                    revision=updated_m.revision,
                    payload=updated_m.model_dump(mode="json"),
                    driver_id=updated_m.driver_id,
                    mission_stage=updated_m.mission_stage.value,
                    emergency_priority=updated_m.emergency_priority.value,
                )

    return telemetry
