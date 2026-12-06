"""Two-Stage Ambulance Mission Endpoints — Green Corridor (Healthcare)."""

from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Depends

from ..core.security import get_current_token, require_driver
from ..models.enums import WsEventType
from ..models.schemas import (
    AuthUserOut,
    MissionActivateRequest,
    MissionCancelRequest,
    MissionOut,
    MissionPriorityUpdateRequest,
    StartTransportRequest,
)
from ..services.corridor_advisory_service import corridor_advisory_service
from ..services.mission_service import mission_coordinator
from ..websocket.connection_manager import ws_manager

router = APIRouter(prefix="/api/v1/missions", tags=["missions"])


@router.get("/active/me", response_model=Optional[MissionOut])
async def get_my_active_mission(
    user: AuthUserOut = Depends(require_driver),
    token: str = Depends(get_current_token),
) -> Optional[MissionOut]:
    return await mission_coordinator.restore_driver_active_mission(user, token)


@router.get("/advisory/me")
async def get_my_corridor_advisory(
    user: AuthUserOut = Depends(require_driver),
) -> dict:
    fleet = [
        f
        for f in mission_coordinator.get_fleet_snapshot(user.organization_id)
        if f.ambulance_id == user.assigned_ambulance_id
    ]
    active_all = mission_coordinator.get_active_missions_for_org(user.organization_id)
    my_active = [m for m in active_all if m.ambulance_id == user.assigned_ambulance_id]
    if not my_active:
        return {"active": False, "next_junction": None, "advisory_only": True}

    res = corridor_advisory_service.evaluate_corridor_advisories(
        fleet=fleet,
        active_missions=my_active,
        start_camera_workers=False,
        record_history=False,
    )
    advs = res.get("active_advisories") or []
    nxt = advs[0] if advs else None
    if not nxt:
        unc = (res.get("mission_uncertainties") or {}).get(my_active[0].id)
        return {
            "active": True,
            "next_junction": None,
            "simulated_corridor_status": "INSUFFICIENT_DATA",
            "reason": unc or "No upcoming monitored Bengaluru junction on current leg",
            "advisory_only": True,
            "safety_notice": "Simulated advisory only — obey physical traffic signals.",
        }
    return {
        "active": True,
        "next_junction": nxt["junction_name"],
        "approach": nxt["approach"],
        "road_distance_m": nxt["road_distance_m"],
        "arrival_eta_sec": nxt["arrival_eta_sec"],
        "eta_is_planning_estimate": nxt["eta_is_planning_estimate"],
        "simulated_corridor_status": nxt.get("signal_priority_state") or nxt["state"],
        "simulated_signal_phase": nxt.get("simulated_signal_phase"),
        "advisory_only": True,
        "safety_notice": "Simulated advisory only — obey physical traffic signals.",
    }


@router.get("/history/me", response_model=list[MissionOut])
async def get_my_mission_history(
    user: AuthUserOut = Depends(require_driver),
    token: str = Depends(get_current_token),
) -> list[MissionOut]:
    return await mission_coordinator.restore_driver_mission_history(user, token)


@router.post("/activate", response_model=MissionOut, status_code=201)
async def activate_mission(
    payload: MissionActivateRequest,
    user: AuthUserOut = Depends(require_driver),
    token: str = Depends(get_current_token),
) -> MissionOut:
    mission = await mission_coordinator.activate_mission(user, payload, access_token=token)
    await ws_manager.broadcast_event(
        event_type=WsEventType.MISSION_STARTED,
        organization_id=user.organization_id,
        ambulance_id=mission.ambulance_id,
        mission_id=mission.id,
        revision=mission.revision,
        payload=mission.model_dump(mode="json"),
    )
    return mission


@router.patch("/{mission_id}/priority", response_model=MissionOut)
async def update_mission_priority(
    mission_id: str,
    payload: MissionPriorityUpdateRequest,
    user: AuthUserOut = Depends(require_driver),
    token: str = Depends(get_current_token),
) -> MissionOut:
    mission, change = await mission_coordinator.update_mission_priority(
        user,
        mission_id,
        payload.emergency_priority,
        payload.reason,
        access_token=token,
    )
    if change is not None:
        body = mission.model_dump(mode="json")
        body["priority_change"] = change.model_dump(mode="json")
        await ws_manager.broadcast_event(
            event_type=WsEventType.MISSION_PRIORITY_UPDATED,
            organization_id=user.organization_id,
            ambulance_id=mission.ambulance_id,
            mission_id=mission.id,
            revision=mission.revision,
            payload=body,
            driver_id=mission.driver_id,
            mission_stage=mission.mission_stage.value,
            emergency_priority=mission.emergency_priority.value,
            hospital_id=mission.destination_hospital_id,
        )
    return mission


@router.post("/{mission_id}/emergency-arrived", response_model=MissionOut)
async def mark_emergency_arrived(
    mission_id: str,
    user: AuthUserOut = Depends(require_driver),
    token: str = Depends(get_current_token),
) -> MissionOut:
    mission = await mission_coordinator.mark_emergency_location_reached(
        user, mission_id, access_token=token
    )
    await ws_manager.broadcast_event(
        event_type=WsEventType.MISSION_STAGE_UPDATED,
        organization_id=user.organization_id,
        ambulance_id=mission.ambulance_id,
        mission_id=mission.id,
        revision=mission.revision,
        payload=mission.model_dump(mode="json"),
    )
    return mission


@router.post("/{mission_id}/start-transport", response_model=MissionOut)
async def start_patient_transport(
    mission_id: str,
    payload: StartTransportRequest,
    user: AuthUserOut = Depends(require_driver),
    token: str = Depends(get_current_token),
) -> MissionOut:
    mission = await mission_coordinator.start_patient_transport(
        user, mission_id, payload.destination_hospital_id, access_token=token
    )
    await ws_manager.broadcast_event(
        event_type=WsEventType.MISSION_STAGE_UPDATED,
        organization_id=user.organization_id,
        ambulance_id=mission.ambulance_id,
        mission_id=mission.id,
        revision=mission.revision,
        payload=mission.model_dump(mode="json"),
    )
    if mission.route:
        await ws_manager.broadcast_event(
            event_type=WsEventType.ROUTE_UPDATED,
            organization_id=user.organization_id,
            ambulance_id=mission.ambulance_id,
            mission_id=mission.id,
            revision=mission.revision,
            payload=mission.model_dump(mode="json"),
        )
    return mission


@router.post("/{mission_id}/change-destination", response_model=MissionOut)
async def change_destination_hospital(
    mission_id: str,
    payload: StartTransportRequest,
    user: AuthUserOut = Depends(require_driver),
    token: str = Depends(get_current_token),
) -> MissionOut:
    mission, prev_hosp = await mission_coordinator.change_destination_hospital(
        user, mission_id, payload.destination_hospital_id, access_token=token
    )
    await ws_manager.broadcast_event(
        event_type=WsEventType.HOSPITAL_INCOMING_UPDATED,
        organization_id=user.organization_id,
        ambulance_id=mission.ambulance_id,
        mission_id=mission.id,
        revision=mission.revision,
        payload=mission.model_dump(mode="json"),
        driver_id=mission.driver_id,
        mission_stage=mission.mission_stage.value,
        emergency_priority=mission.emergency_priority.value,
        hospital_id=mission.destination_hospital_id,
        previous_hospital_id=prev_hosp,
    )
    if mission.route:
        await ws_manager.broadcast_event(
            event_type=WsEventType.ROUTE_UPDATED,
            organization_id=user.organization_id,
            ambulance_id=mission.ambulance_id,
            mission_id=mission.id,
            revision=mission.revision,
            payload=mission.model_dump(mode="json"),
        )
    return mission


@router.post("/{mission_id}/complete", response_model=MissionOut)
async def complete_mission(
    mission_id: str,
    user: AuthUserOut = Depends(require_driver),
    token: str = Depends(get_current_token),
) -> MissionOut:
    mission = await mission_coordinator.confirm_hospital_arrival(
        user, mission_id, access_token=token
    )
    await ws_manager.broadcast_event(
        event_type=WsEventType.MISSION_COMPLETED,
        organization_id=user.organization_id,
        ambulance_id=mission.ambulance_id,
        mission_id=mission.id,
        revision=mission.revision,
        payload=mission.model_dump(mode="json"),
    )
    return mission


@router.post("/{mission_id}/cancel", response_model=MissionOut)
async def cancel_mission(
    mission_id: str,
    payload: Optional[MissionCancelRequest] = None,
    user: AuthUserOut = Depends(require_driver),
    token: str = Depends(get_current_token),
) -> MissionOut:
    reason = payload.reason if payload else None
    mission = await mission_coordinator.cancel_mission(
        user, mission_id, reason, access_token=token
    )
    await ws_manager.broadcast_event(
        event_type=WsEventType.MISSION_CANCELLED,
        organization_id=user.organization_id,
        ambulance_id=mission.ambulance_id,
        mission_id=mission.id,
        revision=mission.revision,
        payload=mission.model_dump(mode="json"),
    )
    return mission
