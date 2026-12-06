"""Traffic Officer Endpoints (Protected by OFFICER Role) — Green Corridor (Healthcare)."""

from __future__ import annotations

from datetime import datetime
import json
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, Query

from ..core.config import ROOT_DIR
from ..core.security import get_current_token, require_officer
from ..models.enums import (
    EmergencyPriority,
    GpsSource,
    GpsState,
    MissionStage,
    MissionStatus,
    MissionType,
)
from ..models.schemas import AuthUserOut, FleetAmbulanceOut, GpsTelemetryOut, MissionOut, OfficerHospitalOverviewOut
from ..services import hospital_directory, supabase_service
from ..services.advisory_history_store import advisory_history_store
from ..services.corridor_advisory_service import corridor_advisory_service
from ..services.hospital_state_service import hospital_state_service
from ..services.mission_service import mission_coordinator
from ..services.queue_clearance_service import queue_clearance_service

router = APIRouter(prefix="/api/v1/officers", tags=["officers"])


def _row_to_mission(row: Dict, amb_meta: Dict, drv_name: str) -> MissionOut:
    hosp = (
        hospital_directory.get_hospital(row["destination_hospital_id"])
        if row.get("destination_hospital_id")
        else None
    )
    return MissionOut(
        id=row["id"],
        mission_code=row["mission_code"],
        ambulance_id=row["ambulance_id"],
        ambulance_code=amb_meta.get("ambulance_code", row["ambulance_id"]),
        vehicle_registration=amb_meta.get("vehicle_registration", row["ambulance_id"]),
        driver_id=row["driver_id"],
        driver_name=drv_name,
        organization_id=row["organization_id"],
        mission_type=MissionType(row["mission_type"]),
        emergency_priority=EmergencyPriority(row["emergency_priority"]),
        mission_stage=MissionStage(row["mission_stage"]),
        destination_hospital_id=hosp.id if hosp else None,
        destination_hospital_name=hosp.hospital_name if hosp else None,
        status=MissionStatus(row["status"]),
        revision=int(row.get("revision") or 1),
        started_at=datetime.fromisoformat(row["started_at"]),
        emergency_arrival_at=datetime.fromisoformat(row["emergency_arrival_at"]) if row.get("emergency_arrival_at") else None,
        patient_pickup_at=datetime.fromisoformat(row["patient_pickup_at"]) if row.get("patient_pickup_at") else None,
        hospital_arrival_at=datetime.fromisoformat(row["hospital_arrival_at"]) if row.get("hospital_arrival_at") else None,
        completed_at=datetime.fromisoformat(row["completed_at"]) if row.get("completed_at") else None,
        cancelled_at=datetime.fromisoformat(row["cancelled_at"]) if row.get("cancelled_at") else None,
    )


@router.get("/fleet", response_model=List[FleetAmbulanceOut])
async def get_fleet(
    user: AuthUserOut = Depends(require_officer),
    token: str = Depends(get_current_token),
) -> List[FleetAmbulanceOut]:
    local_fleet = {f.ambulance_id: f for f in mission_coordinator.get_fleet_snapshot(user.organization_id)}
    db_ambs = await supabase_service.postgrest_select(
        "ambulances", f"organization_id=eq.{user.organization_id}&select=*", access_token=token
    )
    if not db_ambs:
        return list(local_fleet.values())

    db_locs = await supabase_service.postgrest_select("vehicle_latest_location", "select=*", access_token=token) or []
    loc_by_amb = {l["ambulance_id"]: l for l in db_locs}
    db_active = await supabase_service.postgrest_select(
        "missions", f"organization_id=eq.{user.organization_id}&status=eq.ACTIVE&select=*", access_token=token
    ) or []
    active_by_amb = {m["ambulance_id"]: m for m in db_active}

    result: List[FleetAmbulanceOut] = []
    for a in db_ambs:
        aid = a["id"]
        if aid in local_fleet:
            result.append(local_fleet[aid])
            continue
        loc_row = loc_by_amb.get(aid)
        latest_loc = None
        if loc_row:
            spd = loc_row.get("speed_kmh")
            latest_loc = GpsTelemetryOut(
                ambulance_id=aid,
                latitude=loc_row["latitude"],
                longitude=loc_row["longitude"],
                speed_kmh=spd,
                speed_display=f"{round(spd)} km/h" if spd is not None else "Speed unavailable",
                heading=loc_row.get("heading"),
                accuracy_m=loc_row.get("accuracy_m"),
                gps_source=GpsSource(loc_row.get("gps_source") or "SMARTPHONE_GPS"),
                gps_state=GpsState(loc_row.get("gps_state") or "AVAILABLE"),
                recorded_at=datetime.fromisoformat(loc_row["recorded_at"]),
                received_at=datetime.fromisoformat(loc_row["received_at"]),
            )
        m_row = active_by_amb.get(aid)
        active_m = _row_to_mission(m_row, a, "Assigned Driver") if m_row else None
        result.append(
            FleetAmbulanceOut(
                ambulance_id=aid,
                ambulance_code=a["ambulance_code"],
                vehicle_registration=a["vehicle_registration"],
                vehicle_name=a["vehicle_name"],
                operational_status="ON_MISSION" if active_m else a.get("operational_status", "AVAILABLE"),
                active_mission=active_m,
                latest_location=latest_loc,
            )
        )
    return result


@router.get("/missions/active", response_model=List[MissionOut])
async def get_active_missions(
    user: AuthUserOut = Depends(require_officer),
    token: str = Depends(get_current_token),
) -> List[MissionOut]:
    local_active = {m.id: m for m in mission_coordinator.get_active_missions_for_org(user.organization_id)}
    db_active = await supabase_service.postgrest_select(
        "missions", f"organization_id=eq.{user.organization_id}&status=eq.ACTIVE&select=*", access_token=token
    )
    if not db_active:
        return list(local_active.values())

    ambs = await supabase_service.postgrest_select("ambulances", "select=id,ambulance_code,vehicle_registration", access_token=token) or []
    amb_map = {a["id"]: a for a in ambs}
    for row in db_active:
        if row["id"] not in local_active:
            m_obj = _row_to_mission(row, amb_map.get(row["ambulance_id"], {}), "Driver")
            if m_obj.mission_stage == MissionStage.TRANSPORTING_PATIENT and m_obj.destination_hospital_id:
                vll = await supabase_service.postgrest_select(
                    "vehicle_latest_location",
                    f"ambulance_id=eq.{row['ambulance_id']}&select=latitude,longitude",
                    access_token=token,
                )
                fb_lat = vll[0].get("latitude") if vll else None
                fb_lng = vll[0].get("longitude") if vll else None
                m_obj = m_obj.model_copy(
                    update={
                        "route": await mission_coordinator._compute_route_for_ambulance(
                            row["ambulance_id"], m_obj.destination_hospital_id, fb_lat, fb_lng
                        )
                    }
                )
            local_active[row["id"]] = m_obj
    return list(local_active.values())


@router.get("/missions/history", response_model=List[MissionOut])
async def get_mission_history(
    user: AuthUserOut = Depends(require_officer),
    token: str = Depends(get_current_token),
) -> List[MissionOut]:
    local_hist = {m.id: m for m in mission_coordinator.get_mission_history_for_org(user.organization_id)}
    db_hist = await supabase_service.postgrest_select(
        "missions", f"organization_id=eq.{user.organization_id}&order=started_at.desc&limit=50&select=*", access_token=token
    )
    if not db_hist:
        return list(local_hist.values())

    ambs = await supabase_service.postgrest_select("ambulances", "select=id,ambulance_code,vehicle_registration", access_token=token) or []
    amb_map = {a["id"]: a for a in ambs}
    for row in db_hist:
        if row["id"] not in local_hist:
            local_hist[row["id"]] = _row_to_mission(row, amb_map.get(row["ambulance_id"], {}), "Driver")
    return sorted(local_hist.values(), key=lambda m: m.started_at, reverse=True)


@router.get("/ai-evaluation")
async def get_ai_evaluation(
    _user: AuthUserOut = Depends(require_officer),
) -> dict:
    report = queue_clearance_service.get_evaluation_report()
    if report is None:
        return {
            "available": False,
            "reason": "Queue clearance model evaluation report not generated yet",
        }
    return {"available": True, **report}


@router.get("/simulation-benchmark")
async def get_simulation_benchmark(
    _user: AuthUserOut = Depends(require_officer),
) -> dict:
    bench_path = ROOT_DIR / "ml" / "artifacts" / "phase_i_benchmark_report.json"
    if not bench_path.exists():
        return {"available": False, "reason": "Phase I SUMO benchmark report not generated yet"}
    try:
        data = json.loads(bench_path.read_text(encoding="utf-8"))
        return {"available": True, **data}
    except Exception as exc:
        return {"available": False, "reason": f"Failed to read benchmark report: {exc}"}


@router.get("/advisories")
async def get_corridor_advisories(
    user: AuthUserOut = Depends(require_officer),
) -> dict:
    fleet = mission_coordinator.get_fleet_snapshot(user.organization_id)
    active_missions = mission_coordinator.get_active_missions_for_org(user.organization_id)
    return corridor_advisory_service.evaluate_corridor_advisories(
        fleet=fleet,
        active_missions=active_missions,
        start_camera_workers=False,
        record_history=True,
    )


@router.get("/advisories/history")
async def get_advisory_history(
    limit: int = Query(default=50, ge=1, le=200),
    junction_id: Optional[str] = Query(default=None),
    _user: AuthUserOut = Depends(require_officer),
) -> dict:
    items = advisory_history_store.read_recent(limit=limit, junction_id=junction_id)
    return {
        "advisory_only": True,
        "count": len(items),
        "decisions": items,
    }


@router.get("/hospitals", response_model=List[OfficerHospitalOverviewOut])
async def get_officer_hospitals(
    _user: AuthUserOut = Depends(require_officer),
) -> List[OfficerHospitalOverviewOut]:
    out: List[OfficerHospitalOverviewOut] = []
    for h in hospital_directory.VERIFIED_BENGALURU_HOSPITALS:
        incoming = mission_coordinator.get_incoming_for_hospital(h.id)
        avail = hospital_state_service.get_availability(h.id)
        out.append(
            OfficerHospitalOverviewOut(
                id=h.id,
                hospital_name=h.hospital_name,
                short_name=h.short_name,
                area=h.area,
                address=h.address,
                category=h.category,
                latitude=h.latitude,
                longitude=h.longitude,
                incoming_ambulance_count=len(incoming),
                availability=avail,
            )
        )
    return out
