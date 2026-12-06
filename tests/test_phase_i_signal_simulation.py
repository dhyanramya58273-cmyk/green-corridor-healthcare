"""
Phase I — Intelligent Traffic Signal Simulation & Performance Evaluation Tests
Green Corridor (Healthcare) — Bengaluru
"""

from __future__ import annotations

import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.core import security
from backend.main import app
from backend.models.enums import UserRole
from backend.models.schemas import AuthUserOut
from backend.services import gps_service
from backend.services.mission_service import mission_coordinator
from backend.services.signal_simulation_service import (
    ALL_RED_DURATION_SEC,
    RECOVERY_HOLD_SEC,
    YELLOW_DURATION_SEC,
    SignalStateMachine,
    compute_adaptive_lead_time_sec,
    compute_preparation_lead_time_sec,
    evaluate_signal_state_for_advisory,
)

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

OFF_001 = AuthUserOut(
    id="99999999-9999-9999-9999-999999999999",
    staff_id="OFF-001",
    full_name="Officer 001",
    role=UserRole.OFFICER,
    organization_id="BLR-HEALTH-01",
)

TOKENS = {"tok-109": DRV_109, "tok-off": OFF_001}


@pytest.fixture(autouse=True)
def setup_phase_i():
    mission_coordinator.reset_for_tests()
    gps_service.reset_gps_state_for_tests()
    security.set_test_token_resolver(lambda tok: TOKENS.get(tok))
    yield
    security.set_test_token_resolver(None)


@pytest.fixture()
def client():
    return TestClient(app)


def test_signal_safe_phase_transitions_and_spillback_withdrawal():
    sm = SignalStateMachine("JNC-BLR-01")
    # Default starts NORMAL on NS axis; request from West (EW axis) must go PREPARING -> YELLOW -> ALL_RED -> EMERGENCY_GREEN
    lead = compute_preparation_lead_time_sec(predicted_clearance_sec=12.0, uncertainty_high_sec=16.0)
    assert lead == 26.0  # 16.0 + 5.0 transition + 5.0 safety margin

    s1 = sm.step(dt_sec=1.0, request_active=True, target_approach="West", target_mission_id="m1", arrival_eta_sec=35.0, lead_time_sec=lead)
    assert s1.phase_state == "PREPARING"

    s2 = sm.step(dt_sec=1.0, request_active=True, target_approach="West", target_mission_id="m1", arrival_eta_sec=24.0, lead_time_sec=lead)
    assert s2.phase_state == "YELLOW"

    # Must stay in YELLOW for YELLOW_DURATION_SEC before ALL_RED
    s_y = sm.step(dt_sec=YELLOW_DURATION_SEC, request_active=True, target_approach="West", target_mission_id="m1", arrival_eta_sec=21.0, lead_time_sec=lead)
    assert s_y.phase_state == "ALL_RED"
    assert s_y.active_green_axis == "NONE"

    # Must stay in ALL_RED for ALL_RED_DURATION_SEC before EMERGENCY_GREEN
    s_g = sm.step(dt_sec=ALL_RED_DURATION_SEC, request_active=True, target_approach="West", target_mission_id="m1", arrival_eta_sec=19.0, lead_time_sec=lead)
    assert s_g.phase_state == "EMERGENCY_GREEN"
    assert s_g.active_green_axis == "EW"
    assert s_g.safety_violations == 0

    # Downstream blockage or GPS loss withdraws EMERGENCY_GREEN -> RECOVERY -> YELLOW -> ALL_RED -> NORMAL
    s_rec = sm.step(dt_sec=1.0, request_active=True, target_approach="West", target_mission_id="m1", arrival_eta_sec=15.0, lead_time_sec=lead, downstream_blocked=True)
    assert s_rec.phase_state == "RECOVERY"
    s_ry = sm.step(dt_sec=RECOVERY_HOLD_SEC, request_active=False, target_approach=None, target_mission_id=None, arrival_eta_sec=None, lead_time_sec=None)
    assert s_ry.phase_state == "YELLOW"
    s_rar = sm.step(dt_sec=YELLOW_DURATION_SEC, request_active=False, target_approach=None, target_mission_id=None, arrival_eta_sec=None, lead_time_sec=None)
    assert s_rar.phase_state == "ALL_RED"
    assert s_rar.active_green_axis == "NONE"
    s_norm = sm.step(dt_sec=ALL_RED_DURATION_SEC, request_active=False, target_approach=None, target_mission_id=None, arrival_eta_sec=None, lead_time_sec=None)
    assert s_norm.phase_state == "NORMAL"
    assert s_norm.safety_violations == 0


def test_adaptive_lead_time_and_anti_starvation_cap():
    # Same-axis green needs no 5s transition overhead; conflicting axis adds 5s
    same_axis = compute_adaptive_lead_time_sec(
        predicted_clearance_sec=10.0,
        uncertainty_high_sec=14.0,
        current_green_axis="NS",
        requested_approach="South",
        cross_traffic_stopped=0,
        emergency_priority="P1",
    )
    diff_axis = compute_adaptive_lead_time_sec(
        predicted_clearance_sec=10.0,
        uncertainty_high_sec=14.0,
        current_green_axis="EW",
        requested_approach="South",
        cross_traffic_stopped=0,
        emergency_priority="P1",
    )
    assert same_axis is not None and diff_axis is not None
    assert diff_axis - same_axis == pytest.approx(5.0, abs=0.2)

    # Heavy cross-traffic and lower priority dampens lead time to protect cross-traffic
    heavy_cross = compute_adaptive_lead_time_sec(
        predicted_clearance_sec=10.0,
        uncertainty_high_sec=14.0,
        current_green_axis="EW",
        requested_approach="South",
        cross_traffic_stopped=8,
        emergency_priority="P2",
    )
    assert heavy_cross is not None
    assert heavy_cross < diff_axis

    # Anti-starvation cap triggers RECOVERY once max_emergency_green_sec is reached
    sm = SignalStateMachine("JNC-BLR-01", max_emergency_green_sec=6.0)
    sm.step(dt_sec=1.0, request_active=True, target_approach="South", target_mission_id="m2", arrival_eta_sec=5.0, lead_time_sec=10.0)
    assert sm.state.phase_state == "PREPARING"
    sm.step(dt_sec=1.0, request_active=True, target_approach="South", target_mission_id="m2", arrival_eta_sec=4.0, lead_time_sec=10.0)
    assert sm.state.phase_state == "EMERGENCY_GREEN"
    s_cap = sm.step(dt_sec=6.0, request_active=True, target_approach="South", target_mission_id="m2", arrival_eta_sec=2.0, lead_time_sec=10.0)
    assert s_cap.phase_state == "RECOVERY"
    assert s_cap.safety_violations == 0


def test_advisory_signal_mapping_states():
    st_blk, _, _ = evaluate_signal_state_for_advisory(
        advisory_state="BLOCKED", approach="South", arrival_eta_sec=20.0, predicted_clearance_sec=10.0, uncertainty_high_sec=14.0
    )
    assert st_blk == "BLOCKED"

    st_ins, _, _ = evaluate_signal_state_for_advisory(
        advisory_state="INSUFFICIENT_DATA", approach="South", arrival_eta_sec=None, predicted_clearance_sec=None, uncertainty_high_sec=None
    )
    assert st_ins == "INSUFFICIENT_DATA"

    st_rec, _, _ = evaluate_signal_state_for_advisory(
        advisory_state="PASSED", approach="South", arrival_eta_sec=0.0, predicted_clearance_sec=10.0, uncertainty_high_sec=14.0
    )
    assert st_rec == "RECOVERY"


def test_driver_advisory_and_officer_benchmark_endpoints(client: TestClient):
    # Officer benchmark endpoint returns real SUMO report & RBAC blocks driver
    assert client.get("/api/v1/officers/simulation-benchmark", headers={"Authorization": "Bearer tok-109"}).status_code == 403
    r_b = client.get("/api/v1/officers/simulation-benchmark", headers={"Authorization": "Bearer tok-off"})
    assert r_b.status_code == 200
    bj = r_b.json()
    assert bj["available"] is True
    assert bj["real_world_signals_connected"] is False
    for strat in ("fixed_time", "reactive", "predictive_math", "predictive_lgbm", "adaptive_lgbm"):
        assert strat in bj["summary_by_strategy"]
        assert bj["summary_by_strategy"][strat]["total_safety_violations"] == 0

    # Driver advisory endpoint returns inactive before mission, active advisory during mission, and inactive after cancel
    assert client.get("/api/v1/missions/advisory/me", headers={"Authorization": "Bearer tok-off"}).status_code == 403
    r0 = client.get("/api/v1/missions/advisory/me", headers={"Authorization": "Bearer tok-109"})
    assert r0.status_code == 200
    assert r0.json()["active"] is False

    m = client.post(
        "/api/v1/missions/activate",
        headers={"Authorization": "Bearer tok-109"},
        json={"mission_type": "RESPOND", "emergency_priority": "P1"},
    ).json()
    r1 = client.get("/api/v1/missions/advisory/me", headers={"Authorization": "Bearer tok-109"})
    assert r1.status_code == 200
    assert r1.json()["active"] is True
    assert r1.json()["advisory_only"] is True
