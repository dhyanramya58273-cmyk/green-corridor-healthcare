"""
Authoritative Two-Stage Mission Service with Supabase PostgreSQL Persistence.

Maintainability Note (Phase M.1):
This coordinator currently groups four cohesive responsibilities behind
per-ambulance asyncio locks:
  1. Mission Lifecycle State Machine (activate, scene arrival, stage-2 transport, complete, cancel)
  2. Supabase Persistence & Restart Restoration (_persist_*, restore_*)
  3. Hospital Reception & Handover Coordination (acknowledge, handover, destination change)
  4. Route Refresh & Fleet Snapshot Assembly (refresh_active_route, get_fleet_snapshot)
Future post-hackathon refactoring can split these into separate lifecycle,
persistence, hospital-sync, and audit modules without changing API contracts.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from ..core import security
from ..core.exceptions import AppError
from ..models.enums import (
    EmergencyPriority,
    GpsState,
    HospitalAckStatus,
    MissionStage,
    MissionStatus,
    MissionType,
)
from ..models.schemas import (
    AuthUserOut,
    FleetAmbulanceOut,
    IncomingAmbulanceOut,
    MissionActivateRequest,
    MissionOut,
    PriorityChangeOut,
    RoutePreviewOut,
)
from . import eta_service, gps_service, hospital_directory, routing_service, supabase_service


class MissionCoordinator:
    """
    Maintains authoritative per-ambulance mission state with per-ambulance
    async locks and persists missions & events to Supabase PostgreSQL.
    """

    def __init__(self) -> None:
        self._missions_by_id: Dict[str, MissionOut] = {}
        self._active_by_ambulance: Dict[str, str] = {}
        self._locks: Dict[str, asyncio.Lock] = {}
        self._fleet_registry: Dict[str, Dict[str, str]] = {}
        self._route_progress_idx: Dict[str, int] = {}
        self._deviation_streak: Dict[str, int] = {}
        self._last_reroute_mono: Dict[str, float] = {}

    def _lock_for(self, ambulance_id: str) -> asyncio.Lock:
        if ambulance_id not in self._locks:
            self._locks[ambulance_id] = asyncio.Lock()
        return self._locks[ambulance_id]

    def register_ambulance_context(self, user: AuthUserOut) -> None:
        if user.assigned_ambulance_id:
            self._fleet_registry[user.assigned_ambulance_id] = {
                "ambulance_id": user.assigned_ambulance_id,
                "ambulance_code": user.assigned_ambulance_code or user.assigned_ambulance_id,
                "vehicle_registration": user.assigned_registration or "KA-01-G-1084",
                "vehicle_name": "Emergency Ambulance",
                "organization_id": user.organization_id,
                "driver_id": user.id,
                "driver_name": user.full_name,
            }

    async def activate_mission(
        self,
        user: AuthUserOut,
        req: MissionActivateRequest,
        access_token: Optional[str] = None,
    ) -> MissionOut:
        amb_id = user.assigned_ambulance_id
        if not amb_id:
            raise AppError(403, "NO_AMBULANCE_ASSIGNED", "No ambulance assigned.")

        self.register_ambulance_context(user)

        async with self._lock_for(amb_id):
            if amb_id in self._active_by_ambulance:
                raise AppError(
                    409,
                    "ACTIVE_MISSION_EXISTS",
                    "An active mission already exists for this ambulance.",
                )

            now = datetime.now(timezone.utc)
            mission_id = str(uuid.uuid4())
            mission_code = f"MSN-{now.strftime('%H%M%S')}-{mission_id[:4].upper()}"

            hosp = None
            route_out: Optional[RoutePreviewOut] = None
            if req.mission_type == MissionType.TRANSPORT:
                if not req.destination_hospital_id:
                    raise AppError(
                        422,
                        "HOSPITAL_REQUIRED",
                        "Destination hospital is required when transporting a patient.",
                    )
                hosp = hospital_directory.get_hospital(req.destination_hospital_id)
                if not hosp:
                    raise AppError(422, "INVALID_HOSPITAL", "Selected hospital was not found.")
                stage = MissionStage.TRANSPORTING_PATIENT
                route_out = await self._compute_route_for_ambulance(
                    amb_id, hosp.id, req.origin_lat, req.origin_lng
                )
            else:
                if req.destination_hospital_id:
                    raise AppError(
                        422,
                        "DESTINATION_NOT_ALLOWED",
                        "Respond to emergency missions start without a hospital destination.",
                    )
                stage = MissionStage.RESPONDING_TO_EMERGENCY

            mission = MissionOut(
                id=mission_id,
                mission_code=mission_code,
                ambulance_id=amb_id,
                ambulance_code=user.assigned_ambulance_code or amb_id,
                vehicle_registration=user.assigned_registration or "KA-01-G-1084",
                driver_id=user.id,
                driver_name=user.full_name,
                organization_id=user.organization_id,
                mission_type=req.mission_type,
                emergency_priority=req.emergency_priority,
                mission_stage=stage,
                destination_hospital_id=hosp.id if hosp else None,
                destination_hospital_name=hosp.hospital_name if hosp else None,
                status=MissionStatus.ACTIVE,
                revision=1,
                started_at=now,
                patient_pickup_at=now if stage == MissionStage.TRANSPORTING_PATIENT else None,
                route=route_out,
            )

            await self._persist_new_mission(mission, access_token)
            self._missions_by_id[mission_id] = mission
            self._active_by_ambulance[amb_id] = mission_id
            return mission

    async def mark_emergency_location_reached(
        self,
        user: AuthUserOut,
        mission_id: str,
        access_token: Optional[str] = None,
    ) -> MissionOut:
        mission = self._get_owned_active_mission(user, mission_id)
        async with self._lock_for(mission.ambulance_id):
            if mission.mission_stage != MissionStage.RESPONDING_TO_EMERGENCY:
                raise AppError(
                    409,
                    "INVALID_STAGE_TRANSITION",
                    "Can only mark emergency arrival while responding to emergency.",
                )
            now = datetime.now(timezone.utc)
            updated = mission.model_copy(
                update={
                    "mission_stage": MissionStage.AT_EMERGENCY_LOCATION,
                    "emergency_arrival_at": now,
                    "revision": mission.revision + 1,
                }
            )
            await self._persist_mission_update(
                updated,
                {
                    "mission_stage": updated.mission_stage.value,
                    "emergency_arrival_at": now.isoformat(),
                    "revision": updated.revision,
                },
                "EMERGENCY_LOCATION_REACHED",
                user.id,
                access_token,
            )
            self._missions_by_id[mission_id] = updated
            return updated

    async def start_patient_transport(
        self,
        user: AuthUserOut,
        mission_id: str,
        hospital_id: str,
        access_token: Optional[str] = None,
    ) -> MissionOut:
        mission = self._get_owned_active_mission(user, mission_id)
        hosp = hospital_directory.get_hospital(hospital_id)
        if not hosp:
            raise AppError(422, "INVALID_HOSPITAL", "Selected hospital was not found.")

        async with self._lock_for(mission.ambulance_id):
            if mission.mission_stage not in (
                MissionStage.AT_EMERGENCY_LOCATION,
                MissionStage.RESPONDING_TO_EMERGENCY,
            ):
                raise AppError(
                    409,
                    "INVALID_STAGE_TRANSITION",
                    "Cannot start patient transport from the current mission stage.",
                )
            now = datetime.now(timezone.utc)
            route_out = await self._compute_route_for_ambulance(
                mission.ambulance_id, hosp.id, None, None
            )
            updated = mission.model_copy(
                update={
                    "mission_stage": MissionStage.TRANSPORTING_PATIENT,
                    "destination_hospital_id": hosp.id,
                    "destination_hospital_name": hosp.hospital_name,
                    "hospital_ack_status": HospitalAckStatus.PENDING,
                    "patient_pickup_at": now,
                    "revision": mission.revision + 1,
                    "route": route_out,
                }
            )
            await self._persist_mission_update(
                updated,
                {
                    "mission_stage": updated.mission_stage.value,
                    "destination_hospital_id": hosp.id,
                    "patient_pickup_at": now.isoformat(),
                    "revision": updated.revision,
                },
                "PATIENT_TRANSPORT_STARTED",
                user.id,
                access_token,
            )
            self._missions_by_id[mission_id] = updated
            return updated

    async def confirm_hospital_arrival(
        self,
        user: AuthUserOut,
        mission_id: str,
        access_token: Optional[str] = None,
    ) -> MissionOut:
        mission = self._get_owned_active_mission(user, mission_id)
        async with self._lock_for(mission.ambulance_id):
            if mission.mission_stage != MissionStage.TRANSPORTING_PATIENT:
                raise AppError(
                    409,
                    "INVALID_STAGE_TRANSITION",
                    "Can only confirm hospital arrival during patient transport.",
                )
            now = datetime.now(timezone.utc)
            updated = mission.model_copy(
                update={
                    "mission_stage": MissionStage.COMPLETED,
                    "status": MissionStatus.COMPLETED,
                    "hospital_arrival_at": now,
                    "completed_at": now,
                    "revision": mission.revision + 1,
                    "route": None,
                }
            )
            await self._persist_mission_update(
                updated,
                {
                    "mission_stage": updated.mission_stage.value,
                    "status": updated.status.value,
                    "hospital_arrival_at": now.isoformat(),
                    "completed_at": now.isoformat(),
                    "revision": updated.revision,
                },
                "MISSION_COMPLETED",
                user.id,
                access_token,
            )
            self._missions_by_id[mission_id] = updated
            self._active_by_ambulance.pop(mission.ambulance_id, None)
            return updated

    async def cancel_mission(
        self,
        user: AuthUserOut,
        mission_id: str,
        reason: Optional[str] = None,
        access_token: Optional[str] = None,
    ) -> MissionOut:
        mission = self._get_owned_active_mission(user, mission_id)
        async with self._lock_for(mission.ambulance_id):
            now = datetime.now(timezone.utc)
            updated = mission.model_copy(
                update={
                    "mission_stage": MissionStage.CANCELLED,
                    "status": MissionStatus.CANCELLED,
                    "cancelled_at": now,
                    "revision": mission.revision + 1,
                    "route": None,
                }
            )
            await self._persist_mission_update(
                updated,
                {
                    "mission_stage": updated.mission_stage.value,
                    "status": updated.status.value,
                    "cancelled_at": now.isoformat(),
                    "cancellation_reason": reason or "Driver cancelled",
                    "revision": updated.revision,
                },
                "MISSION_CANCELLED",
                user.id,
                access_token,
            )
            self._missions_by_id[mission_id] = updated
            self._active_by_ambulance.pop(mission.ambulance_id, None)
            return updated

    async def _persist_new_mission(self, mission: MissionOut, access_token: Optional[str]) -> None:
        if not access_token or security._test_token_resolver is not None:
            return
        inserted = await supabase_service.postgrest_insert(
            "missions",
            {
                "id": mission.id,
                "mission_code": mission.mission_code,
                "ambulance_id": mission.ambulance_id,
                "driver_id": mission.driver_id,
                "organization_id": mission.organization_id,
                "mission_type": mission.mission_type.value,
                "emergency_priority": mission.emergency_priority.value,
                "mission_stage": mission.mission_stage.value,
                "destination_hospital_id": mission.destination_hospital_id,
                "status": mission.status.value,
                "revision": mission.revision,
                "started_at": mission.started_at.isoformat(),
                "patient_pickup_at": mission.patient_pickup_at.isoformat() if mission.patient_pickup_at else None,
            },
            access_token=access_token,
        )
        if not inserted:
            raise AppError(503, "DATABASE_WRITE_FAILED", "Unable to save mission to database.")
        await supabase_service.postgrest_insert(
            "mission_events",
            {
                "mission_id": mission.id,
                "event_type": "MISSION_STARTED",
                "actor_id": mission.driver_id,
                "event_details": {
                    "mission_type": mission.mission_type.value,
                    "priority": mission.emergency_priority.value,
                },
            },
            access_token=access_token,
        )

    async def _persist_mission_update(
        self,
        mission: MissionOut,
        patch_fields: Dict[str, object],
        event_type: str,
        actor_id: str,
        access_token: Optional[str],
    ) -> None:
        if not access_token or security._test_token_resolver is not None:
            return
        updated_rows = await supabase_service.postgrest_update(
            "missions",
            f"id=eq.{mission.id}",
            patch_fields,
            access_token=access_token,
        )
        if not updated_rows:
            raise AppError(503, "DATABASE_WRITE_FAILED", "Unable to save mission update to database.")
        await supabase_service.postgrest_insert(
            "mission_events",
            {
                "mission_id": mission.id,
                "event_type": event_type,
                "actor_id": actor_id,
                "event_details": patch_fields,
            },
            access_token=access_token,
        )

    async def _fetch_priority_history(
        self, mission_id: str, access_token: Optional[str]
    ) -> List[PriorityChangeOut]:
        if not access_token or security._test_token_resolver is not None:
            return []
        rows = await supabase_service.postgrest_select(
            "mission_priority_history",
            f"mission_id=eq.{mission_id}&order=changed_at.asc&select=mission_id,previous_priority,new_priority,changed_by_staff_id,changed_at,reason",
            access_token=access_token,
        )
        if not rows:
            return []
        return [
            PriorityChangeOut(
                mission_id=r["mission_id"],
                previous_priority=EmergencyPriority(r["previous_priority"]),
                new_priority=EmergencyPriority(r["new_priority"]),
                changed_by=r["changed_by_staff_id"],
                changed_at=datetime.fromisoformat(r["changed_at"]),
                reason=r.get("reason"),
            )
            for r in rows
        ]

    async def restore_driver_active_mission(
        self,
        user: AuthUserOut,
        access_token: str,
    ) -> Optional[MissionOut]:
        existing = self.get_active_mission_for_driver(user)
        if existing:
            return existing
        rows = await supabase_service.postgrest_select(
            "missions",
            f"driver_id=eq.{user.id}&status=eq.ACTIVE&select=*",
            access_token=access_token,
        )
        if not rows:
            return None
        row = rows[0]
        hosp = hospital_directory.get_hospital(row["destination_hospital_id"]) if row.get("destination_hospital_id") else None
        route_out = None
        if row.get("mission_stage") == MissionStage.TRANSPORTING_PATIENT.value and hosp:
            fb_lat, fb_lng = None, None
            if gps_service.get_latest_gps(row["ambulance_id"]) is None:
                vll_rows = await supabase_service.postgrest_select(
                    "vehicle_latest_location",
                    f"ambulance_id=eq.{row['ambulance_id']}&select=latitude,longitude",
                    access_token=access_token,
                )
                if vll_rows:
                    fb_lat = vll_rows[0].get("latitude")
                    fb_lng = vll_rows[0].get("longitude")
            route_out = await self._compute_route_for_ambulance(
                row["ambulance_id"], hosp.id, fb_lat, fb_lng
            )
        prio_hist = await self._fetch_priority_history(row["id"], access_token)
        m = MissionOut(
            id=row["id"],
            mission_code=row["mission_code"],
            ambulance_id=row["ambulance_id"],
            ambulance_code=user.assigned_ambulance_code or row["ambulance_id"],
            vehicle_registration=user.assigned_registration or "KA-01-G-1084",
            driver_id=row["driver_id"],
            driver_name=user.full_name,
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
            route=route_out,
            priority_history=prio_hist,
        )
        self._missions_by_id[m.id] = m
        self._active_by_ambulance[m.ambulance_id] = m.id
        return m

    async def refresh_active_route(self, ambulance_id: str) -> Optional[MissionOut]:
        mission_id = self._active_by_ambulance.get(ambulance_id)
        if not mission_id:
            return None
        mission = self._missions_by_id.get(mission_id)
        if (
            not mission
            or mission.status != MissionStatus.ACTIVE
            or mission.mission_stage != MissionStage.TRANSPORTING_PATIENT
            or not mission.destination_hospital_id
        ):
            return mission

        latest = gps_service.get_latest_gps(ambulance_id)
        if not latest:
            return mission

        # If we already have a valid route, check progress & deviation before calling OSRM
        if mission.route and len(mission.route.coordinates) >= 2:
            last_idx = self._route_progress_idx.get(mission_id, 0)
            prog = routing_service.compute_route_progress(
                latest.latitude, latest.longitude, mission.route.coordinates, last_idx=last_idx
            )
            self._route_progress_idx[mission_id] = prog["progress_idx"]

            is_moving = latest.speed_kmh is not None and latest.speed_kmh > 3.0
            if prog["deviated"] and is_moving:
                streak = self._deviation_streak.get(mission_id, 0) + 1
                self._deviation_streak[mission_id] = streak
                now_m = time.monotonic()
                last_r = self._last_reroute_mono.get(mission_id, 0.0)
                if streak < 2 or (now_m - last_r) < 12.0:
                    return mission
                self._last_reroute_mono[mission_id] = now_m
                self._deviation_streak[mission_id] = 0
                self._route_progress_idx[mission_id] = 0
            else:
                self._deviation_streak[mission_id] = 0
                rem_m = prog["remaining_distance_m"]
                smoothed = gps_service.get_smoothed_moving_speed(ambulance_id)
                eta = eta_service.calculate_eta(rem_m, latest.speed_kmh, latest.gps_state, smoothed)
                trimmed_route = mission.route.model_copy(
                    update={
                        "distance_meters": rem_m,
                        "distance_km": round(rem_m / 1000.0, 2),
                        "eta_minutes": eta.eta_minutes,
                        "eta_label": eta.eta_label,
                        "actual_speed_kmh": eta.actual_speed_kmh,
                        "actual_speed_display": eta.actual_speed_display,
                    }
                )
                updated = mission.model_copy(update={"route": trimmed_route, "revision": mission.revision + 1})
                self._missions_by_id[mission_id] = updated
                return updated

        route_out = await self._compute_route_for_ambulance(
            ambulance_id, mission.destination_hospital_id, None, None
        )
        if route_out is None:
            return mission

        if self._active_by_ambulance.get(ambulance_id) != mission_id:
            return None

        updated = mission.model_copy(
            update={"route": route_out, "revision": mission.revision + 1}
        )
        self._missions_by_id[mission_id] = updated
        return updated

    async def _compute_route_for_ambulance(
        self,
        ambulance_id: str,
        hospital_id: str,
        fallback_lat: Optional[float],
        fallback_lng: Optional[float],
    ) -> Optional[RoutePreviewOut]:
        hosp = hospital_directory.get_hospital(hospital_id)
        if not hosp:
            return None

        latest = gps_service.get_latest_gps(ambulance_id)
        lat = latest.latitude if latest else fallback_lat
        lng = latest.longitude if latest else fallback_lng
        if lat is None or lng is None:
            return None

        try:
            osrm_res = await routing_service.fetch_osrm_road_route(
                lat, lng, hosp.latitude, hosp.longitude
            )
        except AppError:
            return None

        gps_state = latest.gps_state if latest else GpsState.UNAVAILABLE
        actual_speed = latest.speed_kmh if latest else None
        smoothed = gps_service.get_smoothed_moving_speed(ambulance_id)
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
            steps=osrm_res.steps,
        )

    def _get_owned_active_mission(self, user: AuthUserOut, mission_id: str) -> MissionOut:
        mission = self._missions_by_id.get(mission_id)
        if not mission:
            raise AppError(404, "MISSION_NOT_FOUND", "Mission not found.")
        if mission.driver_id != user.id or mission.ambulance_id != user.assigned_ambulance_id:
            raise AppError(403, "FORBIDDEN", "You are not authorized to modify this mission.")
        if mission.status != MissionStatus.ACTIVE:
            raise AppError(409, "MISSION_NOT_ACTIVE", "Mission is no longer active.")
        return mission

    def get_active_mission_for_driver(self, user: AuthUserOut) -> Optional[MissionOut]:
        if not user.assigned_ambulance_id:
            return None
        mid = self._active_by_ambulance.get(user.assigned_ambulance_id)
        if not mid:
            return None
        m = self._missions_by_id.get(mid)
        if m and m.driver_id == user.id and m.status == MissionStatus.ACTIVE:
            return m
        return None

    def get_active_missions_for_org(self, organization_id: str) -> List[MissionOut]:
        return [
            self._missions_by_id[mid]
            for mid in self._active_by_ambulance.values()
            if mid in self._missions_by_id and self._missions_by_id[mid].organization_id == organization_id
        ]

    def get_mission_history_for_org(self, organization_id: str) -> List[MissionOut]:
        return sorted(
            [m for m in self._missions_by_id.values() if m.organization_id == organization_id],
            key=lambda m: m.started_at,
            reverse=True,
        )

    def get_mission_history_for_driver(self, user: AuthUserOut) -> List[MissionOut]:
        return sorted(
            [
                m
                for m in self._missions_by_id.values()
                if m.driver_id == user.id and m.ambulance_id == user.assigned_ambulance_id
            ],
            key=lambda m: m.started_at,
            reverse=True,
        )

    async def restore_driver_mission_history(
        self,
        user: AuthUserOut,
        access_token: str,
    ) -> List[MissionOut]:
        local_map = {
            m.id: m
            for m in self.get_mission_history_for_driver(user)
        }
        rows = await supabase_service.postgrest_select(
            "missions",
            f"driver_id=eq.{user.id}&order=started_at.desc&limit=25&select=*",
            access_token=access_token,
        )
        if rows:
            for row in rows:
                if row["id"] in local_map:
                    continue
                hosp = hospital_directory.get_hospital(row["destination_hospital_id"]) if row.get("destination_hospital_id") else None
                prio_hist = await self._fetch_priority_history(row["id"], access_token)
                local_map[row["id"]] = MissionOut(
                    id=row["id"],
                    mission_code=row["mission_code"],
                    ambulance_id=row["ambulance_id"],
                    ambulance_code=user.assigned_ambulance_code or row["ambulance_id"],
                    vehicle_registration=user.assigned_registration or "KA-01-G-1084",
                    driver_id=row["driver_id"],
                    driver_name=user.full_name,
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
                    priority_history=prio_hist,
                )
        return sorted(local_map.values(), key=lambda m: m.started_at, reverse=True)

    async def update_mission_priority(
        self,
        user: AuthUserOut,
        mission_id: str,
        new_priority: EmergencyPriority,
        reason: Optional[str] = None,
        access_token: Optional[str] = None,
    ) -> tuple[MissionOut, Optional[PriorityChangeOut]]:
        mission = self._get_owned_active_mission(user, mission_id)
        async with self._lock_for(mission.ambulance_id):
            mission = self._get_owned_active_mission(user, mission_id)
            if mission.mission_stage not in (
                MissionStage.RESPONDING_TO_EMERGENCY,
                MissionStage.AT_EMERGENCY_LOCATION,
                MissionStage.TRANSPORTING_PATIENT,
            ):
                raise AppError(409, "INVALID_STAGE_TRANSITION", "Priority cannot be changed in this mission stage.")
            if mission.emergency_priority == new_priority:
                return mission, None

            clean_reason = reason.strip() if isinstance(reason, str) and reason.strip() else None
            now = datetime.now(timezone.utc)

            if access_token and security._test_token_resolver is None:
                rpc_res = await supabase_service.postgrest_rpc(
                    "update_active_mission_priority",
                    {
                        "p_mission_id": mission.id,
                        "p_new_priority": new_priority.value,
                        "p_reason": clean_reason,
                    },
                    access_token=access_token,
                )
                if not rpc_res:
                    raise AppError(503, "DATABASE_WRITE_FAILED", "Unable to save priority update to database.")
                if isinstance(rpc_res, dict) and rpc_res.get("revision"):
                    next_rev = int(rpc_res["revision"])
                else:
                    next_rev = mission.revision + 1
            else:
                next_rev = mission.revision + 1

            change = PriorityChangeOut(
                mission_id=mission.id,
                previous_priority=mission.emergency_priority,
                new_priority=new_priority,
                changed_by=user.staff_id,
                changed_at=now,
                reason=clean_reason,
            )
            updated = mission.model_copy(
                update={
                    "emergency_priority": new_priority,
                    "revision": next_rev,
                    "priority_history": [*mission.priority_history, change],
                }
            )
            self._missions_by_id[mission_id] = updated
            return updated, change

    async def change_destination_hospital(
        self,
        user: AuthUserOut,
        mission_id: str,
        hospital_id: str,
        access_token: Optional[str] = None,
    ) -> tuple[MissionOut, Optional[str]]:
        mission = self._get_owned_active_mission(user, mission_id)
        hosp = hospital_directory.get_hospital(hospital_id)
        if not hosp:
            raise AppError(422, "INVALID_HOSPITAL", "Selected hospital was not found.")
        async with self._lock_for(mission.ambulance_id):
            if mission.mission_stage != MissionStage.TRANSPORTING_PATIENT:
                raise AppError(409, "INVALID_STAGE_TRANSITION", "Destination can only be changed during patient transport.")
            prev_hospital_id = mission.destination_hospital_id
            now = datetime.now(timezone.utc)
            route_out = await self._compute_route_for_ambulance(mission.ambulance_id, hosp.id, None, None)
            updated = mission.model_copy(
                update={
                    "destination_hospital_id": hosp.id,
                    "destination_hospital_name": hosp.hospital_name,
                    "hospital_ack_status": HospitalAckStatus.PENDING,
                    "hospital_ack_at": None,
                    "revision": mission.revision + 1,
                    "route": route_out,
                }
            )
            await self._persist_mission_update(
                updated,
                {
                    "destination_hospital_id": hosp.id,
                    "hospital_ack_status": HospitalAckStatus.PENDING.value,
                    "hospital_ack_at": None,
                    "revision": updated.revision,
                    "updated_at": now.isoformat(),
                },
                "DESTINATION_CHANGED",
                user.id,
                access_token,
            )
            self._missions_by_id[mission_id] = updated
            return updated, prev_hospital_id

    async def acknowledge_incoming_mission(
        self,
        user: AuthUserOut,
        mission_id: str,
        note: Optional[str] = None,
        access_token: Optional[str] = None,
    ) -> MissionOut:
        mission = self._missions_by_id.get(mission_id)
        if not mission:
            raise AppError(404, "MISSION_NOT_FOUND", "Mission not found.")
        if mission.destination_hospital_id != user.assigned_hospital_id:
            raise AppError(403, "FORBIDDEN", "Mission is not assigned to your hospital.")
        if mission.mission_stage != MissionStage.TRANSPORTING_PATIENT or mission.status != MissionStatus.ACTIVE:
            raise AppError(409, "INVALID_STAGE_TRANSITION", "Can only acknowledge active transporting missions.")

        async with self._lock_for(mission.ambulance_id):
            now = datetime.now(timezone.utc)
            updated = mission.model_copy(
                update={
                    "hospital_ack_status": HospitalAckStatus.ACKNOWLEDGED,
                    "hospital_ack_at": now,
                    "revision": mission.revision + 1,
                }
            )
            await self._persist_mission_update(
                updated,
                {
                    "hospital_ack_status": HospitalAckStatus.ACKNOWLEDGED.value,
                    "hospital_ack_at": now.isoformat(),
                    "hospital_ack_by": user.id,
                    "revision": updated.revision,
                },
                "HOSPITAL_ACKNOWLEDGED",
                user.id,
                access_token,
            )
            self._missions_by_id[mission_id] = updated
            return updated

    async def confirm_patient_handover(
        self,
        user: AuthUserOut,
        mission_id: str,
        access_token: Optional[str] = None,
    ) -> MissionOut:
        mission = self._missions_by_id.get(mission_id)
        if not mission:
            raise AppError(404, "MISSION_NOT_FOUND", "Mission not found.")
        if mission.destination_hospital_id != user.assigned_hospital_id:
            raise AppError(403, "FORBIDDEN", "Mission is not assigned to your hospital.")
        if mission.status == MissionStatus.CANCELLED:
            raise AppError(409, "INVALID_STAGE_TRANSITION", "Cannot confirm handover for a cancelled mission.")

        async with self._lock_for(mission.ambulance_id):
            now = datetime.now(timezone.utc)
            updated = mission.model_copy(
                update={
                    "hospital_ack_status": HospitalAckStatus.HANDOVER_CONFIRMED,
                    "hospital_ack_at": mission.hospital_ack_at or now,
                    "patient_handover_at": now,
                    "revision": mission.revision + 1,
                }
            )
            await self._persist_mission_update(
                updated,
                {
                    "hospital_ack_status": HospitalAckStatus.HANDOVER_CONFIRMED.value,
                    "patient_handover_at": now.isoformat(),
                    "patient_handover_by": user.id,
                    "revision": updated.revision,
                },
                "PATIENT_HANDOVER_CONFIRMED",
                user.id,
                access_token,
            )
            self._missions_by_id[mission_id] = updated
            return updated

    def _to_incoming_out(self, m: MissionOut) -> IncomingAmbulanceOut:
        return IncomingAmbulanceOut(
            mission_id=m.id,
            mission_code=m.mission_code,
            ambulance_id=m.ambulance_id,
            ambulance_code=m.ambulance_code,
            vehicle_registration=m.vehicle_registration,
            emergency_priority=m.emergency_priority,
            mission_stage=m.mission_stage,
            status=m.status,
            destination_hospital_id=m.destination_hospital_id or "",
            destination_hospital_name=m.destination_hospital_name or "",
            remaining_distance_km=m.route.distance_km if m.route else None,
            eta_minutes=m.route.eta_minutes if m.route else None,
            eta_label=m.route.eta_label if m.route else None,
            hospital_ack_status=m.hospital_ack_status or HospitalAckStatus.PENDING,
            hospital_ack_at=m.hospital_ack_at,
            hospital_arrival_at=m.hospital_arrival_at,
            patient_handover_at=m.patient_handover_at,
            started_at=m.started_at,
            priority_history=m.priority_history,
        )

    def get_incoming_for_hospital(self, hospital_id: str) -> List[IncomingAmbulanceOut]:
        items = [
            self._to_incoming_out(m)
            for m in self._missions_by_id.values()
            if m.status == MissionStatus.ACTIVE
            and m.mission_stage == MissionStage.TRANSPORTING_PATIENT
            and m.destination_hospital_id == hospital_id
        ]
        return sorted(items, key=lambda x: (x.eta_minutes if x.eta_minutes is not None else 9999, x.started_at))

    def get_history_for_hospital(self, hospital_id: str) -> List[IncomingAmbulanceOut]:
        items = [
            self._to_incoming_out(m)
            for m in self._missions_by_id.values()
            if m.status in (MissionStatus.COMPLETED, MissionStatus.CANCELLED)
            and m.destination_hospital_id == hospital_id
        ]
        return sorted(items, key=lambda x: x.started_at, reverse=True)

    def get_fleet_snapshot(self, organization_id: str) -> List[FleetAmbulanceOut]:
        amb_ids = set(self._fleet_registry.keys()) | set(self._active_by_ambulance.keys())
        result: List[FleetAmbulanceOut] = []
        for amb_id in sorted(amb_ids):
            meta = self._fleet_registry.get(amb_id, {})
            if meta.get("organization_id", organization_id) != organization_id:
                continue
            mid = self._active_by_ambulance.get(amb_id)
            active_m = self._missions_by_id.get(mid) if mid else None
            latest_loc = gps_service.get_latest_gps(amb_id)

            eta_min = active_m.route.eta_minutes if (active_m and active_m.route) else None
            eta_lbl = active_m.route.eta_label if (active_m and active_m.route) else None
            rem_km = active_m.route.distance_km if (active_m and active_m.route) else None

            result.append(
                FleetAmbulanceOut(
                    ambulance_id=amb_id,
                    ambulance_code=meta.get("ambulance_code", amb_id),
                    vehicle_registration=meta.get("vehicle_registration", amb_id),
                    vehicle_name=meta.get("vehicle_name", "Emergency Ambulance"),
                    operational_status="ON_MISSION" if active_m else "AVAILABLE",
                    driver_id=meta.get("driver_id"),
                    driver_name=meta.get("driver_name"),
                    active_mission=active_m,
                    latest_location=latest_loc,
                    eta_minutes=eta_min,
                    eta_label=eta_lbl,
                    remaining_distance_km=rem_km,
                )
            )
        return result

    def reset_for_tests(self) -> None:
        self._missions_by_id.clear()
        self._active_by_ambulance.clear()
        self._locks.clear()
        self._fleet_registry.clear()
        self._route_progress_idx.clear()
        self._deviation_streak.clear()
        self._last_reroute_mono.clear()


mission_coordinator = MissionCoordinator()
