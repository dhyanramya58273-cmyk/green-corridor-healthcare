"""
Phase F — Predictive Green Corridor Preparation & Explainable AI Advisory Tests
Green Corridor (Healthcare) — Bengaluru
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient

from backend.core import security
from backend.main import app
from backend.models.enums import (
    EmergencyPriority,
    GpsSource,
    GpsState,
    MissionStage,
    MissionStatus,
    MissionType,
    UserRole,
)
from backend.models.schemas import AuthUserOut
from backend.services import gps_service
from backend.services.advisory_history_store import AdvisoryHistoryStore
from backend.services.corridor_advisory_service import (
    BENGALURU_JUNCTIONS,
    CorridorAdvisoryService,
    corridor_advisory_service,
    detect_upcoming_junctions_for_mission,
)
from backend.services.mission_service import mission_coordinator

DRV_109 = AuthUserOut(
    id="11111111-1111-1111-1111-111111111111",
    staff_id="109",
    full_name="Driver 109",
    role=UserRole.DRIVER,
    organization_id="BLR-HEALTH-01",
    assigned_ambulance_id="aaaa1111-1111-1111-1111-111111111111",
    assigned_ambulance_code="AMB-BLR-01",
    assigned_registration="KA-01-G-1081",
    assigned_gps_device_id="GPS-001",
)

DRV_102 = AuthUserOut(
    id="22222222-2222-2222-2222-222222222222",
    staff_id="102",
    full_name="Driver 102",
    role=UserRole.DRIVER,
    organization_id="BLR-HEALTH-01",
    assigned_ambulance_id="aaaa2222-2222-2222-2222-222222222222",
    assigned_ambulance_code="AMB-BLR-02",
    assigned_registration="KA-01-G-1082",
    assigned_gps_device_id="GPS-002",
)

OFF_001 = AuthUserOut(
    id="99999999-9999-9999-9999-999999999999",
    staff_id="OFF-001",
    full_name="Officer 001",
    role=UserRole.OFFICER,
    organization_id="BLR-HEALTH-01",
)

TOKENS = {"tok-109": DRV_109, "tok-102": DRV_102, "tok-off": OFF_001}


class FakeCamService:
    def __init__(self, junctions_map: dict):
        self._map = junctions_map

    def get_all_junctions(self, start_workers: bool = False):
        return list(self._map.values())


@pytest.fixture(autouse=True)
def setup_phase_f(tmp_path: Path):
    mission_coordinator.reset_for_tests()
    gps_service.reset_gps_state_for_tests()
    corridor_advisory_service._hist = AdvisoryHistoryStore(tmp_path / "adv_hist.jsonl")
    corridor_advisory_service._hold_started_mono.clear()
    corridor_advisory_service._last_was_held_or_blocked.clear()
    security.set_test_token_resolver(lambda tok: TOKENS.get(tok))
    yield
    security.set_test_token_resolver(None)


@pytest.fixture()
def client():
    return TestClient(app)


def _make_loc(lat, lng, speed_kmh=40.0, heading_deg=0.0, gps_state=GpsState.AVAILABLE, accuracy_m=8.0, recent_moving=None):
    return SimpleNamespace(
        latitude=lat,
        longitude=lng,
        speed_kmh=speed_kmh,
        recent_moving_speed_kmh=recent_moving,
        heading_deg=heading_deg,
        gps_state=gps_state,
        accuracy_m=accuracy_m,
        gps_source=GpsSource.DEDICATED_VEHICLE_GPS,
        is_simulated=True,
    )


def test_upcoming_junction_detection_and_eta_on_osrm_route():
    # Route heading North from South of Dairy Circle (12.9396, 77.6012) to Hudson Circle (12.9669, 77.5872)
    route_coords = [
        [12.9320, 77.6012],
        [12.9396, 77.6012],  # Dairy Circle
        [12.9550, 77.5950],
        [12.9669, 77.5872],  # Hudson Circle
    ]
    mission = SimpleNamespace(
        id="m1",
        mission_code="MSN-1",
        ambulance_id=DRV_109.assigned_ambulance_id,
        ambulance_code="AMB-BLR-01",
        emergency_priority=EmergencyPriority.P1,
        mission_stage=MissionStage.TRANSPORTING_PATIENT,
        status=MissionStatus.ACTIVE,
    )

    # Ambulance is ~500m South of Dairy Circle moving at 36 km/h (10 m/s)
    loc_moving = _make_loc(12.9351, 77.6012, speed_kmh=36.0, heading_deg=0.0)
    matches, err = detect_upcoming_junctions_for_mission(
        mission=mission, location=loc_moving, route_coords=route_coords
    )
    assert err is None
    assert len(matches) == 2
    assert matches[0]["junction"].id == "JNC-BLR-01"
    assert matches[0]["approach"] == "South"  # Traveling North -> entering from South
    assert matches[0]["eta_is_planning_estimate"] is False
    assert 40.0 <= matches[0]["arrival_eta_sec"] <= 60.0

    # When stationary with no speed history -> planning estimate flagged
    loc_stopped = _make_loc(12.9351, 77.6012, speed_kmh=0.0, heading_deg=0.0, recent_moving=None)
    matches_stop, _ = detect_upcoming_junctions_for_mission(
        mission=mission, location=loc_stopped, route_coords=route_coords
    )
    assert matches_stop[0]["eta_is_planning_estimate"] is True

    # When ambulance is already North of Dairy Circle (past Dairy Circle by > 100m) -> Dairy Circle excluded
    loc_past = _make_loc(12.9460, 77.5985, speed_kmh=36.0, heading_deg=340.0)
    matches_past, _ = detect_upcoming_junctions_for_mission(
        mission=mission, location=loc_past, route_coords=route_coords
    )
    assert all(m["junction"].id != "JNC-BLR-01" for m in matches_past)
    assert matches_past[0]["junction"].id == "JNC-BLR-02"


def test_stage1_destination_free_heading_vs_uncertain():
    mission = SimpleNamespace(
        id="m-stage1",
        mission_code="MSN-S1",
        ambulance_id=DRV_109.assigned_ambulance_id,
        ambulance_code="AMB-BLR-01",
        emergency_priority=EmergencyPriority.P1,
        mission_stage=MissionStage.RESPONDING_TO_EMERGENCY,
        status=MissionStatus.ACTIVE,
    )
    # Stationary without route -> uncertain
    _, err_stop = detect_upcoming_junctions_for_mission(
        mission=mission,
        location=_make_loc(12.9340, 77.6012, speed_kmh=0.0, heading_deg=None),
        route_coords=None,
    )
    assert err_stop is not None

    # Moving Northbound toward Dairy Circle -> detected via heading cone
    matches, err_ok = detect_upcoming_junctions_for_mission(
        mission=mission,
        location=_make_loc(12.9340, 77.6012, speed_kmh=40.0, heading_deg=0.0),
        route_coords=None,
    )
    assert err_ok is None
    assert matches[0]["junction"].id == "JNC-BLR-01"
    assert matches[0]["stage_mode"] == "STAGE_1_HEADING_CONE"


def test_multi_ambulance_conflict_downstream_block_and_cleanup(tmp_path: Path):
    cam_map = {
        "JNC-BLR-01": {
            "id": "JNC-BLR-01",
            "approaches": {
                "South": {"available": True, "stopped": 8, "downstream_occupancy_pct": 25.0},
                "West": {"available": True, "stopped": 6, "downstream_occupancy_pct": 20.0},
                "North": {"available": True, "stopped": 10, "downstream_occupancy_pct": 88.0},
            },
            "queue_clearance_prediction": {
                "available": True,
                "predicted_sec": 14.0,
                "uncertainty_low_sec": 11.0,
                "uncertainty_high_sec": 18.0,
                "model_version": "lgbm-queue-blr-v1.0.0",
            },
        }
    }
    svc = CorridorAdvisoryService(
        cam_service=FakeCamService(cam_map),
        hist_store=AdvisoryHistoryStore(tmp_path / "hist.jsonl"),
    )

    # P1 AMB-BLR-01 approaching Dairy Circle from South (ETA ~25s)
    m1 = SimpleNamespace(
        id="m1",
        mission_code="MSN-1",
        ambulance_id=DRV_109.assigned_ambulance_id,
        ambulance_code="AMB-BLR-01",
        emergency_priority=EmergencyPriority.P1,
        mission_stage=MissionStage.TRANSPORTING_PATIENT,
        status=MissionStatus.ACTIVE,
    )
    f1 = SimpleNamespace(
        ambulance_id=DRV_109.assigned_ambulance_id,
        latest_location=_make_loc(12.9373, 77.6012, speed_kmh=36.0, heading_deg=0.0),
        active_route=SimpleNamespace(coordinates=[[12.9350, 77.6012], [12.9396, 77.6012], [12.9450, 77.6012]]),
    )

    # P2 AMB-BLR-02 approaching Dairy Circle from West (ETA ~30s) -> conflicts with P1!
    m2 = SimpleNamespace(
        id="m2",
        mission_code="MSN-2",
        ambulance_id=DRV_102.assigned_ambulance_id,
        ambulance_code="AMB-BLR-02",
        emergency_priority=EmergencyPriority.P2,
        mission_stage=MissionStage.TRANSPORTING_PATIENT,
        status=MissionStatus.ACTIVE,
    )
    f2 = SimpleNamespace(
        ambulance_id=DRV_102.assigned_ambulance_id,
        latest_location=_make_loc(12.9396, 77.5985, speed_kmh=36.0, heading_deg=90.0),
        active_route=SimpleNamespace(coordinates=[[12.9396, 77.5960], [12.9396, 77.6012], [12.9396, 77.6060]]),
    )

    res = svc.evaluate_corridor_advisories(fleet=[f1, f2], active_missions=[m1, m2], record_history=True)
    by_amb = {a["ambulance_code"]: a for a in res["active_advisories"]}
    assert by_amb["AMB-BLR-01"]["state"] == "PREPARE"
    assert by_amb["AMB-BLR-02"]["state"] == "HOLD"
    assert "AMB-BLR-01" in by_amb["AMB-BLR-02"]["reason"]

    # Deduplication: re-evaluating identical state should not duplicate history rows
    svc.evaluate_corridor_advisories(fleet=[f1, f2], active_missions=[m1, m2], record_history=True)
    hist = svc._hist.read_recent(limit=20)
    assert len(hist) == 2

    # Cancelling m1 withdraws AMB-BLR-01's advisory immediately and frees AMB-BLR-02
    res_after_cancel = svc.evaluate_corridor_advisories(fleet=[f1, f2], active_missions=[m2], record_history=True)
    assert len(res_after_cancel["active_advisories"]) == 1
    assert res_after_cancel["active_advisories"][0]["ambulance_code"] == "AMB-BLR-02"
    assert res_after_cancel["active_advisories"][0]["state"] == "RECOVERING"

    # Downstream occupancy >= 80% on North approach -> BLOCKED
    m3 = SimpleNamespace(
        id="m3",
        mission_code="MSN-3",
        ambulance_id=DRV_109.assigned_ambulance_id,
        ambulance_code="AMB-BLR-01",
        emergency_priority=EmergencyPriority.P1,
        mission_stage=MissionStage.TRANSPORTING_PATIENT,
        status=MissionStatus.ACTIVE,
    )
    f3 = SimpleNamespace(
        ambulance_id=DRV_109.assigned_ambulance_id,
        latest_location=_make_loc(12.9420, 77.6012, speed_kmh=36.0, heading_deg=180.0),
        active_route=SimpleNamespace(coordinates=[[12.9440, 77.6012], [12.9396, 77.6012], [12.9350, 77.6012]]),
    )
    res_blocked = svc.evaluate_corridor_advisories(fleet=[f3], active_missions=[m3], record_history=False)
    assert res_blocked["active_advisories"][0]["state"] == "BLOCKED"


def test_officer_advisories_endpoints_and_rbac(client: TestClient):
    assert client.get("/api/v1/officers/advisories", headers={"Authorization": "Bearer tok-109"}).status_code == 403
    assert client.get("/api/v1/officers/advisories/history", headers={"Authorization": "Bearer tok-109"}).status_code == 403

    r_adv = client.get("/api/v1/officers/advisories", headers={"Authorization": "Bearer tok-off"})
    assert r_adv.status_code == 200
    assert r_adv.json()["advisory_only"] is True
    assert r_adv.json()["physical_signals_connected"] is False

    r_hist = client.get("/api/v1/officers/advisories/history", headers={"Authorization": "Bearer tok-off"})
    assert r_hist.status_code == 200
    assert r_hist.json()["advisory_only"] is True
