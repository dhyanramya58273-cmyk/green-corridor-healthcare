"""
Phase H — Hospital Staff Endpoints (Protected by HOSPITAL_STAFF Role)
Strict hospital-level isolation: staff can access ONLY their assigned hospital.
"""

from __future__ import annotations

from typing import List, Optional
from fastapi import APIRouter, Depends

from ..core.security import get_current_token, require_hospital_staff
from ..models.enums import WsEventType
from ..models.schemas import (
    AuthUserOut,
    HospitalAckRequest,
    HospitalAvailabilityIn,
    HospitalAvailabilityOut,
    IncomingAmbulanceOut,
    MissionOut,
)
from ..services import hospital_directory
from ..services.hospital_state_service import hospital_state_service
from ..services.mission_service import mission_coordinator
from ..websocket.connection_manager import ws_manager

router = APIRouter(prefix="/api/v1/hospital", tags=["hospital_staff"])


@router.get("/overview")
async def get_hospital_overview(
    user: AuthUserOut = Depends(require_hospital_staff),
) -> dict:
    hosp = hospital_directory.get_hospital(user.assigned_hospital_id or "")
    incoming = mission_coordinator.get_incoming_for_hospital(user.assigned_hospital_id or "")
    avail = hospital_state_service.get_availability(user.assigned_hospital_id or "")
    return {
        "hospital": hosp.model_dump(mode="json") if hosp else None,
        "incoming_count": len(incoming),
        "availability": avail.model_dump(mode="json"),
        "staff": {
            "id": user.id,
            "staff_id": user.staff_id,
            "full_name": user.full_name,
        },
    }


@router.get("/incoming", response_model=List[IncomingAmbulanceOut])
async def get_incoming_ambulances(
    user: AuthUserOut = Depends(require_hospital_staff),
) -> List[IncomingAmbulanceOut]:
    return mission_coordinator.get_incoming_for_hospital(user.assigned_hospital_id or "")


@router.get("/history", response_model=List[IncomingAmbulanceOut])
async def get_hospital_mission_history(
    user: AuthUserOut = Depends(require_hospital_staff),
) -> List[IncomingAmbulanceOut]:
    return mission_coordinator.get_history_for_hospital(user.assigned_hospital_id or "")


@router.post("/missions/{mission_id}/acknowledge", response_model=MissionOut)
async def acknowledge_incoming_ambulance(
    mission_id: str,
    payload: Optional[HospitalAckRequest] = None,
    user: AuthUserOut = Depends(require_hospital_staff),
    token: str = Depends(get_current_token),
) -> MissionOut:
    mission = await mission_coordinator.acknowledge_incoming_mission(
        user,
        mission_id,
        note=payload.note if payload else None,
        access_token=token,
    )
    await ws_manager.broadcast_event(
        event_type=WsEventType.HOSPITAL_ACK_UPDATED,
        organization_id=user.organization_id,
        ambulance_id=mission.ambulance_id,
        mission_id=mission.id,
        revision=mission.revision,
        payload=mission.model_dump(mode="json"),
        driver_id=mission.driver_id,
        mission_stage=mission.mission_stage.value,
        emergency_priority=mission.emergency_priority.value,
        hospital_id=mission.destination_hospital_id,
    )
    return mission


@router.post("/missions/{mission_id}/handover", response_model=MissionOut)
async def confirm_patient_handover(
    mission_id: str,
    user: AuthUserOut = Depends(require_hospital_staff),
    token: str = Depends(get_current_token),
) -> MissionOut:
    mission = await mission_coordinator.confirm_patient_handover(
        user,
        mission_id,
        access_token=token,
    )
    await ws_manager.broadcast_event(
        event_type=WsEventType.HOSPITAL_HANDOVER_CONFIRMED,
        organization_id=user.organization_id,
        ambulance_id=mission.ambulance_id,
        mission_id=mission.id,
        revision=mission.revision,
        payload=mission.model_dump(mode="json"),
        driver_id=mission.driver_id,
        mission_stage=mission.mission_stage.value,
        emergency_priority=mission.emergency_priority.value,
        hospital_id=mission.destination_hospital_id,
    )
    return mission


@router.get("/availability", response_model=HospitalAvailabilityOut)
async def get_my_hospital_availability(
    user: AuthUserOut = Depends(require_hospital_staff),
) -> HospitalAvailabilityOut:
    return hospital_state_service.get_availability(user.assigned_hospital_id or "")


@router.put("/availability", response_model=HospitalAvailabilityOut)
async def update_my_hospital_availability(
    payload: HospitalAvailabilityIn,
    user: AuthUserOut = Depends(require_hospital_staff),
    token: str = Depends(get_current_token),
) -> HospitalAvailabilityOut:
    out = await hospital_state_service.update_availability(user, payload, access_token=token)
    await ws_manager.broadcast_hospital_only(
        event_type=WsEventType.HOSPITAL_AVAILABILITY_UPDATED,
        organization_id=user.organization_id,
        hospital_id=out.hospital_id,
        payload=out.model_dump(mode="json"),
    )
    return out
