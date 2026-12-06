"""
Phase 3.1 Navigation Restoration Test Suite — Green Corridor (Healthcare)
Tests OSRM manoeuvre normalization, monotonic route progress shortening,
deviation detection, and controlled automatic rerouting.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.core import security
from backend.main import app
from backend.models.enums import UserRole
from backend.models.schemas import AuthUserOut, RouteStepOut
from backend.services import gps_service
from backend.services.mission_service import mission_coordinator
from backend.services.routing_service import (
    RoadRouteResult,
    _normalize_maneuver,
    compute_route_progress,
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
)


@pytest.fixture(autouse=True)
def setup_nav():
    mission_coordinator.reset_for_tests()
    gps_service.reset_gps_state_for_tests()
    security.set_test_token_resolver(lambda tok: DRV_109 if tok == "tok-109" else None)
    yield
    security.set_test_token_resolver(None)


def test_maneuver_normalization_covers_all_turn_types():
    assert _normalize_maneuver({"maneuver": {"type": "turn", "modifier": "left"}, "name": "MG Road", "distance": 150}).instruction == "Turn left"
    assert _normalize_maneuver({"maneuver": {"type": "turn", "modifier": "right"}, "name": "Hosur Road", "distance": 200}).instruction == "Turn right"
    assert _normalize_maneuver({"maneuver": {"type": "turn", "modifier": "slight left"}}).instruction == "Slight left"
    assert _normalize_maneuver({"maneuver": {"type": "turn", "modifier": "slight right"}}).instruction == "Slight right"
    assert _normalize_maneuver({"maneuver": {"type": "roundabout", "exit": 2}}).instruction == "Take exit 2 at roundabout"
    assert _normalize_maneuver({"maneuver": {"type": "turn", "modifier": "uturn"}}).instruction == "Make a U-turn"
    assert _normalize_maneuver({"maneuver": {"type": "arrive"}}).instruction == "Arrive at destination"


def test_route_progress_shortening_and_deviation_detection():
    coords = [
        [12.9700, 77.5900],
        [12.9710, 77.5900],
        [12.9720, 77.5900],
        [12.9730, 77.5900],
    ]
    # Progress at index 2 shortens remaining distance
    p0 = compute_route_progress(12.9700, 77.5900, coords, last_idx=0)
    p2 = compute_route_progress(12.9720, 77.5900, coords, last_idx=p0["progress_idx"])
    assert p2["progress_idx"] == 2
    assert p2["deviated"] is False
    assert p2["remaining_distance_m"] < p0["remaining_distance_m"]

    # Off-route > 55m triggers deviation flag
    p_off = compute_route_progress(12.9720, 77.5920, coords, last_idx=2)
    assert p_off["deviated"] is True
    assert p_off["cross_track_m"] > 55.0


def test_controlled_automatic_rerouting_requires_moving_and_confirmation():
    client = TestClient(app)
    initial_route = RoadRouteResult(
        coordinates=[[12.9700, 77.5900], [12.9720, 77.5900], [12.9296, 77.6183]],
        distance_meters=5000.0,
        duration_seconds=500.0,
        steps=[RouteStepOut(instruction="Continue straight", road_name="MG Road", distance_m=500.0)],
    )
    rerouted = RoadRouteResult(
        coordinates=[[12.9720, 77.5930], [12.9296, 77.6183]],
        distance_meters=4800.0,
        duration_seconds=480.0,
        steps=[RouteStepOut(instruction="Turn right", road_name="Brigade Road", distance_m=300.0)],
    )

    mock_osrm = AsyncMock(side_effect=[initial_route, rerouted])
    with patch("backend.services.routing_service.fetch_osrm_road_route", new=mock_osrm):
        act = client.post(
            "/api/v1/missions/activate",
            headers={"Authorization": "Bearer tok-109"},
            json={
                "mission_type": "TRANSPORT",
                "emergency_priority": "P1",
                "destination_hospital_id": "HOSP-BLR-03",
                "origin_lat": 12.9700,
                "origin_lng": 77.5900,
            },
        )
        assert act.status_code == 201
        assert act.json()["route"]["steps"][0]["instruction"] == "Continue straight"

        # 1st off-route moving fix -> should NOT reroute yet (requires 2 consecutive)
        now = datetime.now(timezone.utc)
        client.post(
            "/api/v1/telemetry/gps",
            headers={"Authorization": "Bearer tok-109"},
            json={
                "latitude": 12.9720,
                "longitude": 77.5925,
                "speed_mps": 10.0,
                "recorded_at": now.isoformat(),
            },
        )
        assert mock_osrm.call_count == 1

        # 2nd off-route moving fix -> triggers reroute and updates turn instructions
        from datetime import timedelta
        client.post(
            "/api/v1/telemetry/gps",
            headers={"Authorization": "Bearer tok-109"},
            json={
                "latitude": 12.9720,
                "longitude": 77.5930,
                "speed_mps": 10.0,
                "recorded_at": (now + timedelta(seconds=2)).isoformat(),
            },
        )
        assert mock_osrm.call_count == 2
        active = client.get("/api/v1/missions/active/me", headers={"Authorization": "Bearer tok-109"}).json()
        assert active["route"]["steps"][0]["instruction"] == "Turn right"
        assert active["route"]["steps"][0]["road_name"] == "Brigade Road"
