"""
Phase G — Complete System Verification & Bug-Fix Regression Tests
Green Corridor (Healthcare) — Bengaluru
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import time

from backend.models.enums import EmergencyPriority, GpsSource, GpsState, MissionStage, MissionStatus
from backend.services.advisory_history_store import AdvisoryHistoryStore
from backend.services.camera_vision_service import CameraVisionService, VideoStreamWorker
from backend.services.corridor_advisory_service import (
    CorridorAdvisoryService,
    detect_upcoming_junctions_for_mission,
)


def _loc(lat, lng, speed_kmh=40.0, heading_deg=0.0, gps_state=GpsState.AVAILABLE, accuracy_m=8.0):
    return SimpleNamespace(
        latitude=lat,
        longitude=lng,
        speed_kmh=speed_kmh,
        recent_moving_speed_kmh=None,
        heading_deg=heading_deg,
        gps_state=gps_state,
        accuracy_m=accuracy_m,
        gps_source=GpsSource.DEDICATED_VEHICLE_GPS,
        is_simulated=True,
    )


def test_parallel_and_service_road_rejected_by_65m_threshold():
    # Parallel road ~140m East of Dairy Circle (12.9396, 77.6012 -> ~77.6025)
    parallel_route = [[12.9320, 77.6025], [12.9460, 77.6025]]
    mission = SimpleNamespace(
        id="m-par",
        mission_code="MSN-PAR",
        ambulance_id="amb-1",
        ambulance_code="AMB-BLR-01",
        emergency_priority=EmergencyPriority.P1,
        mission_stage=MissionStage.TRANSPORTING_PATIENT,
        status=MissionStatus.ACTIVE,
    )
    matches, err = detect_upcoming_junctions_for_mission(
        mission=mission,
        location=_loc(12.9340, 77.6025, speed_kmh=40.0, heading_deg=0.0),
        route_coords=parallel_route,
    )
    assert err is None
    assert all(m["junction"].id != "JNC-BLR-01" for m in matches)


def test_opposite_direction_and_off_route_return_insufficient_data():
    route = [[12.9320, 77.6012], [12.9460, 77.6012]]
    mission = SimpleNamespace(
        id="m-opp",
        mission_code="MSN-OPP",
        ambulance_id="amb-1",
        ambulance_code="AMB-BLR-01",
        emergency_priority=EmergencyPriority.P1,
        mission_stage=MissionStage.TRANSPORTING_PATIENT,
        status=MissionStatus.ACTIVE,
    )
    # Heading South (180 deg) on a Northbound (0 deg) route -> rejected
    matches_opp, err_opp = detect_upcoming_junctions_for_mission(
        mission=mission,
        location=_loc(12.9350, 77.6012, speed_kmh=38.0, heading_deg=180.0),
        route_coords=route,
    )
    assert matches_opp == []
    assert err_opp is not None and "opposes" in err_opp.lower()

    # Off-route by > 120m -> rejected
    matches_off, err_off = detect_upcoming_junctions_for_mission(
        mission=mission,
        location=_loc(12.9350, 77.6026, speed_kmh=38.0, heading_deg=0.0),
        route_coords=route,
    )
    assert matches_off == []
    assert err_off is not None and "off active route" in err_off.lower()


def test_camera_staleness_marks_unavailable():
    w = VideoStreamWorker(Path("videos/gettyimages-2101623486-640_adpp.mp4"))
    w._frame_index = 5
    w._status = "RUNNING"
    w._last_frame_mono = time.monotonic() - 25.0  # > 15s stale threshold
    snap = w.snapshot()
    assert snap["is_stale"] is True
    assert snap["status"] == "STALE"


def test_p1_cannot_override_blocked_downstream_and_4_amb_isolation(tmp_path: Path):
    class FakeCam:
        def get_all_junctions(self, start_workers: bool = False):
            return [
                {
                    "id": "JNC-BLR-01",
                    "approaches": {"South": {"available": True, "stopped": 12, "downstream_occupancy_pct": 90.0}},
                    "queue_clearance_prediction": {"available": True, "predicted_sec": 18.0, "uncertainty_low_sec": 14.0, "uncertainty_high_sec": 23.0, "model_version": "lgbm-queue-blr-v1.0.0"},
                },
                {
                    "id": "JNC-BLR-02",
                    "approaches": {"South": {"available": True, "stopped": 4, "downstream_occupancy_pct": 15.0}},
                    "queue_clearance_prediction": {"available": True, "predicted_sec": 8.0, "uncertainty_low_sec": 5.0, "uncertainty_high_sec": 11.0, "model_version": "lgbm-queue-blr-v1.0.0"},
                },
            ]

    svc = CorridorAdvisoryService(cam_service=FakeCam(), hist_store=AdvisoryHistoryStore(tmp_path / "h.jsonl"))
    m1 = SimpleNamespace(id="m1", mission_code="M1", ambulance_id="a1", ambulance_code="AMB-BLR-01", emergency_priority=EmergencyPriority.P1, mission_stage=MissionStage.TRANSPORTING_PATIENT, status=MissionStatus.ACTIVE)
    f1 = SimpleNamespace(ambulance_id="a1", latest_location=_loc(12.9370, 77.6012, 36.0, 0.0), active_route=SimpleNamespace(coordinates=[[12.9350, 77.6012], [12.9396, 77.6012], [12.9440, 77.6012]]))
    m2 = SimpleNamespace(id="m2", mission_code="M2", ambulance_id="a2", ambulance_code="AMB-BLR-02", emergency_priority=EmergencyPriority.P2, mission_stage=MissionStage.TRANSPORTING_PATIENT, status=MissionStatus.ACTIVE)
    f2 = SimpleNamespace(ambulance_id="a2", latest_location=_loc(12.9640, 77.5872, 36.0, 0.0), active_route=SimpleNamespace(coordinates=[[12.9620, 77.5872], [12.9669, 77.5872], [12.9710, 77.5872]]))

    res = svc.evaluate_corridor_advisories(fleet=[f1, f2], active_missions=[m1, m2], record_history=False)
    by_amb = {a["ambulance_code"]: a for a in res["active_advisories"]}
    # P1 at JNC-BLR-01 must still be BLOCKED when downstream >= 80%
    assert by_amb["AMB-BLR-01"]["state"] == "BLOCKED"
    assert by_amb["AMB-BLR-02"]["state"] == "PREPARE"

    # Cancelling m1 leaves m2 completely intact
    res2 = svc.evaluate_corridor_advisories(fleet=[f1, f2], active_missions=[m2], record_history=False)
    assert len(res2["active_advisories"]) == 1
    assert res2["active_advisories"][0]["ambulance_code"] == "AMB-BLR-02"
