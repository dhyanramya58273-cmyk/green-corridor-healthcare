"""
Phase F — Predictive Green Corridor Preparation & Explainable AI Advisory Engine
Green Corridor (Healthcare) — Bengaluru

Connects:
- Live / Virtual GPS telemetry & freshness
- Two-stage ambulance workflow (Stage 1 destination-free, Stage 2 OSRM route)
- Phase D camera vision (YOLO + ByteTrack)
- Phase E SUMO-trained LightGBM + conformal quantile uncertainty
- Multi-ambulance conflict detection & starvation prevention

All outputs are simulation/advisory decisions only. Never commands physical signals.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from ..core.config import settings
from ..models.enums import EmergencyPriority, GpsState, MissionStage, MissionStatus
from .advisory_history_store import AdvisoryHistoryStore, advisory_history_store
from .camera_vision_service import CameraVisionService, camera_vision_service
from .signal_simulation_service import evaluate_signal_state_for_advisory

ADVISORY_STATES = (
    "NORMAL",
    "APPROACHING",
    "PREPARE",
    "HOLD",
    "BLOCKED",
    "INSUFFICIENT_DATA",
    "PASSED",
    "RECOVERING",
)

PRIORITY_RANK = {
    EmergencyPriority.P1.value: 0,
    EmergencyPriority.P2.value: 1,
    EmergencyPriority.P3.value: 2,
}


@dataclass(frozen=True)
class BengaluruJunctionMeta:
    id: str
    name: str
    corridor: str
    lat: float
    lng: float
    usable_lanes: int
    # Primary arterial road bearings (degrees) entering this junction for Stage 1 connectivity check
    road_bearings: Tuple[float, ...]


BENGALURU_JUNCTIONS: List[BengaluruJunctionMeta] = [
    BengaluruJunctionMeta("JNC-BLR-01", "Dairy Circle Junction", "Hosur Road / Bannerghatta Road", 12.9396, 77.6012, 2, (0.0, 90.0, 180.0, 270.0, 145.0, 325.0)),
    BengaluruJunctionMeta("JNC-BLR-02", "Hudson Circle", "Kasturba Road / Nrupathunga Road", 12.9669, 77.5872, 2, (0.0, 90.0, 180.0, 270.0, 340.0, 160.0)),
    BengaluruJunctionMeta("JNC-BLR-03", "Domlur Flyover Junction", "HAL Old Airport Road / IRR", 12.9609, 77.6387, 2, (0.0, 90.0, 180.0, 270.0)),
    BengaluruJunctionMeta("JNC-BLR-04", "Silk Board Junction", "Outer Ring Road / Hosur Road", 12.9177, 77.6238, 3, (0.0, 90.0, 180.0, 270.0, 135.0, 315.0)),
    BengaluruJunctionMeta("JNC-BLR-05", "Hebbal Flyover Junction", "Bellary Road / Outer Ring Road", 13.0358, 77.5970, 3, (0.0, 90.0, 180.0, 270.0)),
    BengaluruJunctionMeta("JNC-BLR-06", "Mekhri Circle", "Bellary Road / Jayamahal Road", 13.0127, 77.5844, 2, (0.0, 90.0, 180.0, 270.0)),
]

JUNCTION_BY_ID: Dict[str, BengaluruJunctionMeta] = {j.id: j for j in BENGALURU_JUNCTIONS}


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def bearing_deg(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    if abs(lat1 - lat2) < 1e-9 and abs(lng1 - lng2) < 1e-9:
        return 0.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def angle_diff_deg(a: float, b: float) -> float:
    d = abs((a - b) % 360.0)
    return 360.0 - d if d > 180.0 else d


def approach_from_travel_bearing(travel_bearing_deg: float) -> str:
    """
    If ambulance travels Northbound (~0 deg) into a junction, it enters from
    the South approach.
    """
    b = travel_bearing_deg % 360.0
    if b >= 315.0 or b < 45.0:
        return "South"
    if 45.0 <= b < 135.0:
        return "West"
    if 135.0 <= b < 225.0:
        return "North"
    return "East"


def _project_point_onto_polyline(
    lat: float, lng: float, coords: List[List[float]]
) -> Tuple[float, float, float]:
    """
    Projects `(lat, lng)` onto `coords` (`[[lat, lng], ...]`).
    Returns `(cross_track_m, cumulative_dist_m, segment_bearing_deg)`.
    """
    if not coords:
        return float("inf"), 0.0, 0.0
    if len(coords) == 1:
        return haversine_m(lat, lng, coords[0][0], coords[0][1]), 0.0, 0.0

    best_dist = float("inf")
    best_cum = 0.0
    best_bearing = 0.0
    cum_so_far = 0.0

    # Local equirectangular scaling around target point for accurate projection
    cos_lat = math.cos(math.radians(lat))
    m_per_deg_lat = 111320.0
    m_per_deg_lng = 111320.0 * max(0.1, cos_lat)

    px = (lng - coords[0][1]) * m_per_deg_lng
    py = (lat - coords[0][0]) * m_per_deg_lat

    for idx in range(len(coords) - 1):
        lat1, lng1 = coords[idx][0], coords[idx][1]
        lat2, lng2 = coords[idx + 1][0], coords[idx + 1][1]
        ax = (lng1 - coords[0][1]) * m_per_deg_lng
        ay = (lat1 - coords[0][0]) * m_per_deg_lat
        bx = (lng2 - coords[0][1]) * m_per_deg_lng
        by = (lat2 - coords[0][0]) * m_per_deg_lat

        dx, dy = bx - ax, by - ay
        seg_len_sq = dx * dx + dy * dy
        seg_len = math.sqrt(seg_len_sq)

        if seg_len_sq <= 1e-6:
            t = 0.0
        else:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len_sq))

        proj_x = ax + t * dx
        proj_y = ay + t * dy
        dist = math.hypot(px - proj_x, py - proj_y)

        if dist < best_dist:
            best_dist = dist
            best_cum = cum_so_far + t * seg_len
            best_bearing = bearing_deg(lat1, lng1, lat2, lng2)

        cum_so_far += seg_len

    return best_dist, best_cum, best_bearing


def detect_upcoming_junctions_for_mission(
    *,
    mission: Any,
    location: Optional[Any],
    route_coords: Optional[List[List[float]]],
    max_cross_track_m: float = 65.0,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """
    Identifies upcoming Bengaluru junctions along an active mission using
    tight 65m cross-track corridor matching, route order, heading alignment,
    GPS accuracy, and road connectivity.
    Returns `(matches, uncertainty_reason)`.
    """
    if location is None:
        return [], "GPS location unavailable"

    gps_state = getattr(location, "gps_state", None)
    if gps_state in (GpsState.STALE, GpsState.UNAVAILABLE):
        return [], f"GPS is {gps_state.value if hasattr(gps_state, 'value') else gps_state}"

    acc = getattr(location, "accuracy_m", None)
    if acc is not None and acc > 50.0:
        return [], f"GPS accuracy too low ({round(acc)} m > 50 m)"

    lat = float(location.latitude)
    lng = float(location.longitude)
    speed_kmh = getattr(location, "speed_kmh", None)
    recent_moving = getattr(location, "recent_moving_speed_kmh", None)
    heading = getattr(location, "heading_deg", None)
    if heading is None:
        heading = getattr(location, "heading", None)

    # Reliable speed calculation (never hardcodes fake vehicle speed for moving GPS)
    if speed_kmh is not None and speed_kmh >= 5.0:
        eff_speed_kmh = float(speed_kmh)
        eta_is_planning = False
    elif recent_moving is not None and recent_moving >= 5.0:
        eff_speed_kmh = float(recent_moving)
        eta_is_planning = False
    else:
        eff_speed_kmh = float(settings.eta_planning_speed_kmh)
        eta_is_planning = True

    stage = getattr(mission, "mission_stage", None)
    matches: List[Dict[str, Any]] = []

    # Stage 2 (or any active mission with OSRM route geometry)
    if route_coords and len(route_coords) >= 2:
        amb_ct_m, amb_prog_m, amb_seg_brg = _project_point_onto_polyline(lat, lng, route_coords)
        if amb_ct_m > 80.0:
            return [], f"Ambulance off active route ({round(amb_ct_m)} m > 80 m); awaiting reroute"
        if speed_kmh is not None and speed_kmh >= 5.0 and heading is not None:
            if angle_diff_deg(float(heading), amb_seg_brg) > 75.0:
                return [], "Ambulance heading opposes active route direction"

        for j in BENGALURU_JUNCTIONS:
            ct_m, j_prog_m, seg_brg = _project_point_onto_polyline(j.lat, j.lng, route_coords)
            if ct_m > max_cross_track_m:
                continue
            rem_m = j_prog_m - amb_prog_m
            if rem_m < -45.0:
                continue  # Already behind ambulance
            passed = -45.0 <= rem_m < 0.0
            dist_m = max(0.0, rem_m)
            eta_sec = round(dist_m / max(1.0, eff_speed_kmh / 3.6), 1)
            matches.append(
                {
                    "junction": j,
                    "approach": approach_from_travel_bearing(seg_brg),
                    "road_distance_m": round(dist_m, 1),
                    "arrival_eta_sec": eta_sec,
                    "eta_is_planning_estimate": eta_is_planning,
                    "passed": passed,
                    "stage_mode": "STAGE_2_OSRM_ROUTE",
                }
            )
        matches.sort(key=lambda x: x["road_distance_m"])
        return matches, None

    # Stage 1 — Destination-free emergency response (heading + road connectivity check)
    if stage == MissionStage.AT_EMERGENCY_LOCATION:
        return [], "Ambulance at emergency scene awaiting hospital selection"

    if speed_kmh is None or speed_kmh < 5.0 or heading is None:
        return [], "Stage 1 destination-free mission: direction uncertain or ambulance stationary"

    for j in BENGALURU_JUNCTIONS:
        direct_m = haversine_m(lat, lng, j.lat, j.lng)
        if direct_m > 1500.0:
            continue
        brg_to_j = bearing_deg(lat, lng, j.lat, j.lng)
        if angle_diff_deg(float(heading), brg_to_j) > 25.0:
            continue
        # Verify road connectivity: travel heading must align with one of the junction's arterial approaches
        if not any(angle_diff_deg(float(heading), rb) <= 30.0 for rb in j.road_bearings):
            continue
        eta_sec = round(direct_m / max(1.0, eff_speed_kmh / 3.6), 1)
        matches.append(
            {
                "junction": j,
                "approach": approach_from_travel_bearing(brg_to_j),
                "road_distance_m": round(direct_m, 1),
                "arrival_eta_sec": eta_sec,
                "eta_is_planning_estimate": eta_is_planning,
                "passed": False,
                "stage_mode": "STAGE_1_HEADING_CONE",
            }
        )
    matches.sort(key=lambda x: x["road_distance_m"])
    if not matches:
        return [], "No monitored Bengaluru junction aligned with current heading"
    return matches, None


class CorridorAdvisoryService:
    def __init__(
        self,
        cam_service: CameraVisionService = camera_vision_service,
        hist_store: AdvisoryHistoryStore = advisory_history_store,
    ) -> None:
        self._cam = cam_service
        self._hist = hist_store
        self._hold_started_mono: Dict[str, float] = {}
        self._last_was_held_or_blocked: Dict[str, bool] = {}

    def evaluate_corridor_advisories(
        self,
        *,
        fleet: List[Any],
        active_missions: List[Any],
        start_camera_workers: bool = False,
        record_history: bool = True,
    ) -> Dict[str, Any]:
        now_iso = datetime.now(timezone.utc).isoformat()
        now_mono = time.monotonic()

        fleet_by_amb = {f.ambulance_id: f for f in fleet}
        cam_junctions = {
            j["id"]: j for j in self._cam.get_all_junctions(start_workers=start_camera_workers)
        }

        raw_advisories: List[Dict[str, Any]] = []
        mission_uncertainties: Dict[str, str] = {}

        for m in active_missions:
            if getattr(m, "status", None) != MissionStatus.ACTIVE:
                continue
            amb = fleet_by_amb.get(m.ambulance_id)
            loc = getattr(amb, "latest_location", None) if amb else None
            route = getattr(amb, "active_route", None) if amb else None
            route_coords = getattr(route, "coordinates", None) if route else None

            matches, unc_reason = detect_upcoming_junctions_for_mission(
                mission=m, location=loc, route_coords=route_coords
            )
            if unc_reason:
                mission_uncertainties[m.id] = unc_reason
                continue

            gps_src = getattr(getattr(loc, "gps_source", None), "value", "UNKNOWN")
            is_sim_gps = bool(getattr(loc, "is_simulated", False))
            provenance_gps = f"{gps_src} (Simulated)" if is_sim_gps else gps_src

            for match in matches[:3]:  # Closest 3 upcoming junctions along route
                j: BengaluruJunctionMeta = match["junction"]
                approach: str = match["approach"]
                eta_sec: float = match["arrival_eta_sec"]
                cam_j = cam_junctions.get(j.id, {})
                cam_app = (cam_j.get("approaches") or {}).get(approach, {})
                qc = cam_j.get("queue_clearance_prediction") or {}

                ds_occ = cam_app.get("downstream_occupancy_pct")
                stopped_q = cam_app.get("stopped")
                cam_ok = bool(cam_app.get("available"))
                qc_ok = bool(qc.get("available")) and qc.get("predicted_sec") is not None

                pred_sec = qc.get("predicted_sec") if qc_ok else None
                unc_lo = qc.get("uncertainty_low_sec") if qc_ok else None
                unc_hi = qc.get("uncertainty_high_sec") if qc_ok else None
                model_ver = qc.get("model_version") or "lgbm-queue-blr-v1.0.0"

                provenance = (
                    f"GPS: {provenance_gps} | "
                    f"Camera: {'RECORDED_DEMO_FOOTAGE' if cam_ok else 'UNAVAILABLE'}"
                )

                prep_win_start: Optional[float] = None
                prep_win_end: Optional[float] = None

                if match["passed"]:
                    state = "PASSED"
                    reason = f"{m.ambulance_code} has just passed {j.name}; withdrawing advisory."
                elif not cam_ok:
                    state = "INSUFFICIENT_DATA"
                    reason = f"Camera detection unavailable for {j.name} ({approach} approach)."
                elif not qc_ok:
                    state = "INSUFFICIENT_DATA"
                    reason = f"Queue clearance prediction unavailable: {qc.get('unavailable_reason') or 'invalid inputs'}."
                elif ds_occ is not None and ds_occ >= 80.0:
                    state = "BLOCKED"
                    reason = f"Downstream occupancy ({ds_occ}%) prevents safe queue clearance on {approach} approach."
                else:
                    conservative_clear = float(unc_hi if unc_hi is not None else pred_sec) + 10.0
                    prep_win_start = round(max(0.0, eta_sec - (conservative_clear + 25.0)), 1)
                    prep_win_end = round(max(0.0, eta_sec - conservative_clear), 1)
                    j_key = f"{m.id}:{j.id}"
                    if eta_sec <= conservative_clear + 25.0:
                        if self._last_was_held_or_blocked.get(j_key):
                            state = "RECOVERING"
                            reason = (
                                f"Downstream/conflict cleared; preparing {approach} approach for {m.ambulance_code} "
                                f"(ETA {eta_sec:.0f}s vs conservative clearance {conservative_clear:.0f}s)."
                            )
                        else:
                            state = "PREPARE"
                            reason = (
                                f"Prepare {approach} approach: {m.ambulance_code} ETA {eta_sec:.0f}s; "
                                f"predicted clearance {pred_sec}s (90% upper {unc_hi}s + 10s safety)."
                            )
                    elif eta_sec <= 300.0:
                        state = "APPROACHING"
                        reason = f"{m.ambulance_code} approaching {j.name} from {approach} ({match['road_distance_m']:.0f} m, ETA {eta_sec:.0f}s)."
                    else:
                        state = "NORMAL"
                        reason = f"{m.ambulance_code} >5 min from {j.name} (ETA {eta_sec:.0f}s)."

                raw_advisories.append(
                    {
                        "mission_id": m.id,
                        "mission_code": m.mission_code,
                        "ambulance_id": m.ambulance_id,
                        "ambulance_code": m.ambulance_code,
                        "priority": m.emergency_priority.value,
                        "junction_id": j.id,
                        "junction_name": j.name,
                        "junction_lat": j.lat,
                        "junction_lng": j.lng,
                        "approach": approach,
                        "road_distance_m": match["road_distance_m"],
                        "arrival_eta_sec": eta_sec,
                        "eta_is_planning_estimate": match["eta_is_planning_estimate"],
                        "stopped_queue_vehicles": stopped_q,
                        "predicted_queue_clearance_sec": pred_sec,
                        "uncertainty_low_sec": unc_lo,
                        "uncertainty_high_sec": unc_hi,
                        "downstream_occupancy_pct": ds_occ,
                        "prep_window_start_sec": prep_win_start,
                        "prep_window_end_sec": prep_win_end,
                        "state": state,
                        "reason": reason,
                        "stage_mode": match["stage_mode"],
                        "data_provenance": provenance,
                        "is_simulated": is_sim_gps or cam_ok,
                        "model_version": model_ver,
                        "evaluated_at": now_iso,
                        "advisory_only": True,
                    }
                )

        # Multi-ambulance conflict resolution per junction
        by_junction: Dict[str, List[Dict[str, Any]]] = {}
        for adv in raw_advisories:
            by_junction.setdefault(adv["junction_id"], []).append(adv)

        for jid, items in by_junction.items():
            active_reqs = [
                a for a in items if a["state"] in ("PREPARE", "APPROACHING", "RECOVERING") and a["arrival_eta_sec"] <= 180.0
            ]
            if len(active_reqs) < 2:
                for a in items:
                    self._last_was_held_or_blocked[f"{a['mission_id']}:{jid}"] = a["state"] in ("HOLD", "BLOCKED")
                continue

            # Check if conflicting approaches overlap within 45s
            def sort_key(a: Dict[str, Any]) -> Tuple[int, int, float, str]:
                h_key = f"{a['mission_id']}:{jid}"
                held_sec = now_mono - self._hold_started_mono.get(h_key, now_mono)
                starvation_boost = 0 if held_sec > 90.0 else 1
                return (
                    PRIORITY_RANK.get(a["priority"], 9),
                    starvation_boost,
                    float(a["arrival_eta_sec"]),
                    a["mission_id"],
                )

            ordered = sorted(active_reqs, key=sort_key)
            winner = ordered[0]
            for rival in ordered[1:]:
                if rival["approach"] == winner["approach"]:
                    continue
                if abs(rival["arrival_eta_sec"] - winner["arrival_eta_sec"]) <= 45.0:
                    # Indistinguishable priority & ETA -> hold both for officer review
                    if (
                        PRIORITY_RANK.get(rival["priority"], 9) == PRIORITY_RANK.get(winner["priority"], 9)
                        and abs(rival["arrival_eta_sec"] - winner["arrival_eta_sec"]) <= 5.0
                    ):
                        for both in (winner, rival):
                            both["state"] = "HOLD"
                            both["reason"] = (
                                f"Held for officer review: equal-priority conflict at {both['junction_name']} "
                                f"({winner['ambulance_code']} {winner['approach']} vs {rival['ambulance_code']} {rival['approach']})."
                            )
                    else:
                        h_key = f"{rival['mission_id']}:{jid}"
                        self._hold_started_mono.setdefault(h_key, now_mono)
                        rival["state"] = "HOLD"
                        rival["reason"] = (
                            f"Held to prevent conflicting corridor with {winner['priority']} {winner['ambulance_code']} "
                            f"({winner['approach']} approach, ETA {winner['arrival_eta_sec']:.0f}s)."
                        )

            for a in items:
                k = f"{a['mission_id']}:{jid}"
                if a["state"] != "HOLD":
                    self._hold_started_mono.pop(k, None)
                self._last_was_held_or_blocked[k] = a["state"] in ("HOLD", "BLOCKED")

        # Cleanup hold tracking for completed/cancelled missions
        active_ids = {m.id for m in active_missions if getattr(m, "status", None) == MissionStatus.ACTIVE}
        for k in list(self._hold_started_mono.keys()):
            if k.split(":")[0] not in active_ids:
                self._hold_started_mono.pop(k, None)
        for k in list(self._last_was_held_or_blocked.keys()):
            if k.split(":")[0] not in active_ids:
                self._last_was_held_or_blocked.pop(k, None)

        for adv in raw_advisories:
            sig_state, sig_cd, sig_phase = evaluate_signal_state_for_advisory(
                advisory_state=adv["state"],
                approach=adv["approach"],
                arrival_eta_sec=adv["arrival_eta_sec"],
                predicted_clearance_sec=adv["predicted_queue_clearance_sec"],
                uncertainty_high_sec=adv["uncertainty_high_sec"],
            )
            adv["signal_priority_state"] = sig_state
            adv["signal_preparation_countdown_sec"] = sig_cd
            adv["simulated_signal_phase"] = sig_phase
            adv["simulation_only"] = True

        if record_history:
            for adv in raw_advisories:
                self._hist.record_advisory(adv)

        # Build per-junction primary summary for Officer Junction Control & City Map
        junction_summaries: Dict[str, Dict[str, Any]] = {}
        for j in BENGALURU_JUNCTIONS:
            j_items = by_junction.get(j.id, [])
            if j_items:
                # Prefer highest urgency / lowest ETA
                primary = min(j_items, key=lambda a: (0 if a["state"] == "PREPARE" else 1, a["arrival_eta_sec"]))
                junction_summaries[j.id] = primary

        return {
            "advisory_only": True,
            "physical_signals_connected": False,
            "evaluated_at": now_iso,
            "active_advisories": raw_advisories,
            "junction_summaries": junction_summaries,
            "mission_uncertainties": mission_uncertainties,
        }


corridor_advisory_service = CorridorAdvisoryService()
