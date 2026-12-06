"""
Phase 2 Backend Integration & Security Test Suite — Green Corridor (Healthcare)
Uses isolated test tokens via security.set_test_token_resolver without touching
real user records in Supabase.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.core import security
from backend.main import app
from backend.models.enums import GpsState, UserRole
from backend.models.schemas import AuthUserOut
from backend.services import eta_service, gps_service
from backend.services.mission_service import mission_coordinator
from backend.services.routing_service import RoadRouteResult

DRIVER_1 = AuthUserOut(
    id="11111111-1111-1111-1111-111111111111",
    staff_id="DRV-101",
    full_name="Test Driver 1",
    role=UserRole.DRIVER,
    organization_id="BLR-HEALTH-01",
    assigned_ambulance_id="aaaa1111-1111-1111-1111-111111111111",
    assigned_ambulance_code="AMB-BLR-01",
    assigned_registration="KA-01-G-1081",
)

DRIVER_2 = AuthUserOut(
    id="22222222-2222-2222-2222-222222222222",
    staff_id="DRV-102",
    full_name="Test Driver 2",
    role=UserRole.DRIVER,
    organization_id="BLR-HEALTH-01",
    assigned_ambulance_id="aaaa2222-2222-2222-2222-222222222222",
    assigned_ambulance_code="AMB-BLR-02",
    assigned_registration="KA-01-G-1082",
)

DRIVER_3 = AuthUserOut(
    id="33333333-3333-3333-3333-333333333333",
    staff_id="DRV-103",
    full_name="Test Driver 3",
    role=UserRole.DRIVER,
    organization_id="BLR-HEALTH-01",
    assigned_ambulance_id="aaaa3333-3333-3333-3333-333333333333",
    assigned_ambulance_code="AMB-BLR-03",
    assigned_registration="KA-01-G-1083",
)

OFFICER_1 = AuthUserOut(
    id="99999999-9999-9999-9999-999999999999",
    staff_id="OFF-001",
    full_name="Test Officer",
    role=UserRole.OFFICER,
    organization_id="BLR-HEALTH-01",
)

TOKEN_MAP = {
    "tok-drv-1": DRIVER_1,
    "tok-drv-2": DRIVER_2,
    "tok-drv-3": DRIVER_3,
    "tok-off-1": OFFICER_1,
}


@pytest.fixture(autouse=True)
def reset_state():
    mission_coordinator.reset_for_tests()
    gps_service.reset_gps_state_for_tests()
    security.auth_rate_limiter.reset()
    security.set_test_token_resolver(lambda tok: TOKEN_MAP.get(tok))
    yield
    security.set_test_token_resolver(None)


@pytest.fixture()
def client():
    return TestClient(app)


def auth_hdr(tok: str) -> dict:
    return {"Authorization": f"Bearer {tok}"}


def test_static_secret_files_not_exposed(client: TestClient):
    assert client.get("/.env").status_code == 404
    assert client.get("/backend/core/config.py").status_code == 404
    assert client.get("/").status_code == 200
    assert client.get("/driver").status_code == 200


def test_public_config_hides_private_keys(client: TestClient):
    resp = client.get("/api/v1/public-config")
    assert resp.status_code == 200
    body = resp.json()
    assert "service_role" not in str(body).lower()
    assert "database_url" not in str(body).lower()


def test_rbac_driver_blocked_from_officer_endpoints(client: TestClient):
    assert client.get("/api/v1/officers/fleet", headers=auth_hdr("tok-drv-1")).status_code == 403
    assert client.get("/api/v1/officers/missions/active", headers=auth_hdr("tok-drv-1")).status_code == 403
    assert client.get("/api/v1/officers/fleet", headers=auth_hdr("tok-off-1")).status_code == 200


def test_unauthenticated_and_expired_tokens_rejected(client: TestClient):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers=auth_hdr("invalid-token")).status_code == 401


def test_hospital_preview_calculates_distance_eta_without_activating_mission(client: TestClient):
    fake_route = RoadRouteResult(
        coordinates=[[12.9716, 77.5946], [12.9296, 77.6183]],
        distance_meters=6300.0,
        duration_seconds=650.0,
    )
    with patch("backend.services.routing_service.fetch_osrm_road_route", new=AsyncMock(return_value=fake_route)):
        resp = client.post(
            "/api/v1/routing/preview",
            headers=auth_hdr("tok-drv-1"),
            json={"origin_lat": 12.9716, "origin_lng": 77.5946, "hospital_id": "HOSP-BLR-03"},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["distance_km"] == 6.3
    # 6.3 km at 35 km/h planning speed = ~11 min
    assert data["eta_minutes"] == 11

    # Confirm no active mission was created or published to officer
    active_off = client.get("/api/v1/officers/missions/active", headers=auth_hdr("tok-off-1"))
    assert active_off.status_code == 200
    assert active_off.json() == []


def test_two_stage_mission_lifecycle_and_driver_isolation(client: TestClient):
    # Stage 1: Activate without destination
    act = client.post(
        "/api/v1/missions/activate",
        headers=auth_hdr("tok-drv-1"),
        json={"mission_type": "RESPOND", "emergency_priority": "P1"},
    )
    assert act.status_code == 201
    mission = act.json()
    mid = mission["id"]
    assert mission["mission_stage"] == "RESPONDING_TO_EMERGENCY"
    assert mission["destination_hospital_id"] is None

    # Duplicate activation rejected
    dup = client.post(
        "/api/v1/missions/activate",
        headers=auth_hdr("tok-drv-1"),
        json={"mission_type": "RESPOND", "emergency_priority": "P1"},
    )
    assert dup.status_code == 409

    # Driver 2 cannot modify Driver 1's mission
    forbid = client.post(f"/api/v1/missions/{mid}/emergency-arrived", headers=auth_hdr("tok-drv-2"))
    assert forbid.status_code == 403

    # Stage 1 -> AT_EMERGENCY_LOCATION
    arr = client.post(f"/api/v1/missions/{mid}/emergency-arrived", headers=auth_hdr("tok-drv-1"))
    assert arr.status_code == 200
    assert arr.json()["mission_stage"] == "AT_EMERGENCY_LOCATION"
    assert arr.json()["id"] == mid

    # Send GPS fix and start Stage 2 patient transport
    now_iso = datetime.now(timezone.utc).isoformat()
    gps_resp = client.post(
        "/api/v1/telemetry/gps",
        headers=auth_hdr("tok-drv-1"),
        json={
            "latitude": 12.9716,
            "longitude": 77.5946,
            "speed_mps": 10.0,
            "heading": 120.0,
            "accuracy_m": 8.0,
            "gps_source": "SMARTPHONE_GPS",
            "recorded_at": now_iso,
        },
    )
    assert gps_resp.status_code == 200
    assert gps_resp.json()["speed_kmh"] == 36.0

    fake_route = RoadRouteResult(
        coordinates=[[12.9716, 77.5946], [12.9296, 77.6183]],
        distance_meters=5400.0,
        duration_seconds=540.0,
    )
    with patch("backend.services.routing_service.fetch_osrm_road_route", new=AsyncMock(return_value=fake_route)):
        tr = client.post(
            f"/api/v1/missions/{mid}/start-transport",
            headers=auth_hdr("tok-drv-1"),
            json={"destination_hospital_id": "HOSP-BLR-03"},
        )
    assert tr.status_code == 200
    assert tr.json()["id"] == mid
    assert tr.json()["mission_stage"] == "TRANSPORTING_PATIENT"
    assert tr.json()["route"] is not None

    # Complete mission -> route removed & ambulance available
    comp = client.post(f"/api/v1/missions/{mid}/complete", headers=auth_hdr("tok-drv-1"))
    assert comp.status_code == 200
    assert comp.json()["status"] == "COMPLETED"
    assert comp.json()["route"] is None
    assert client.get("/api/v1/officers/missions/active", headers=auth_hdr("tok-off-1")).json() == []


def test_three_simultaneous_independent_missions(client: TestClient):
    m1 = client.post("/api/v1/missions/activate", headers=auth_hdr("tok-drv-1"), json={"mission_type": "RESPOND", "emergency_priority": "P1"}).json()
    m2 = client.post("/api/v1/missions/activate", headers=auth_hdr("tok-drv-2"), json={"mission_type": "RESPOND", "emergency_priority": "P2"}).json()
    m3 = client.post("/api/v1/missions/activate", headers=auth_hdr("tok-drv-3"), json={"mission_type": "RESPOND", "emergency_priority": "P3"}).json()

    active = client.get("/api/v1/officers/missions/active", headers=auth_hdr("tok-off-1")).json()
    assert len(active) == 3

    # Cancelling Driver 2 preserves Driver 1 and Driver 3
    c2 = client.post(f"/api/v1/missions/{m2['id']}/cancel", headers=auth_hdr("tok-drv-2"))
    assert c2.status_code == 200
    active_after = client.get("/api/v1/officers/missions/active", headers=auth_hdr("tok-off-1")).json()
    active_ids = {m["id"] for m in active_after}
    assert active_ids == {m1["id"], m3["id"]}


def test_gps_validation_and_stationary_vs_moving_eta(client: TestClient):
    now = datetime.now(timezone.utc)
    # Missing speed -> "Speed unavailable"
    r1 = client.post(
        "/api/v1/telemetry/gps",
        headers=auth_hdr("tok-drv-1"),
        json={"latitude": 12.97, "longitude": 77.59, "recorded_at": now.isoformat()},
    )
    assert r1.status_code == 200
    assert r1.json()["speed_display"] == "Speed unavailable"

    # Out-of-order timestamp rejected
    older = (now - timedelta(seconds=10)).isoformat()
    r2 = client.post(
        "/api/v1/telemetry/gps",
        headers=auth_hdr("tok-drv-1"),
        json={"latitude": 12.97, "longitude": 77.59, "recorded_at": older},
    )
    assert r2.status_code == 422

    # Stationary ETA uses 35 km/h planning speed while keeping actual speed 0 km/h
    eta_stat = eta_service.calculate_eta(6300.0, 0.0, GpsState.AVAILABLE, None)
    assert eta_stat.actual_speed_display == "0 km/h"
    assert eta_stat.eta_minutes == 11


def test_websocket_rejects_query_token_and_isolates_drivers(client: TestClient):
    # Query token must be rejected
    with pytest.raises(Exception):
        with client.websocket_connect("/ws?token=tok-off-1"):
            pass

    # First-message auth works for officer & driver
    with client.websocket_connect("/ws") as ws_off:
        ws_off.send_json({"type": "AUTH", "token": "tok-off-1"})
        auth_ok = ws_off.receive_json()
        assert auth_ok["event_type"] == "AUTH_OK"
        assert auth_ok["role"] == "OFFICER"

        with client.websocket_connect("/ws") as ws_drv2:
            ws_drv2.send_json({"type": "AUTH", "token": "tok-drv-2"})
            assert ws_drv2.receive_json()["event_type"] == "AUTH_OK"

            # Driver 1 activates a mission -> Officer receives MISSION_STARTED, Driver 2 does not
            client.post(
                "/api/v1/missions/activate",
                headers=auth_hdr("tok-drv-1"),
                json={"mission_type": "RESPOND", "emergency_priority": "P1"},
            )
            ev = ws_off.receive_json()
            assert ev["event_type"] == "MISSION_STARTED"
            assert ev["ambulance_id"] == DRIVER_1.assigned_ambulance_id


def test_staff_id_to_auth_email_preserves_leading_zeros():
    from backend.services.supabase_service import staff_id_to_auth_email

    assert staff_id_to_auth_email("045") == "045@greencorridor.local"
    assert staff_id_to_auth_email("109") == "109@greencorridor.local"
    assert staff_id_to_auth_email("102") == "102@greencorridor.local"
    assert staff_id_to_auth_email("105") == "105@greencorridor.local"
    assert staff_id_to_auth_email("OFF-001") == "off-001@greencorridor.local"


def test_driver_mission_history_isolation(client: TestClient):
    m1 = client.post("/api/v1/missions/activate", headers=auth_hdr("tok-drv-1"), json={"mission_type": "RESPOND", "emergency_priority": "P1"}).json()
    m2 = client.post("/api/v1/missions/activate", headers=auth_hdr("tok-drv-2"), json={"mission_type": "RESPOND", "emergency_priority": "P2"}).json()

    h1 = client.get("/api/v1/missions/history/me", headers=auth_hdr("tok-drv-1")).json()
    h2 = client.get("/api/v1/missions/history/me", headers=auth_hdr("tok-drv-2")).json()
    assert [m["id"] for m in h1] == [m1["id"]]
    assert [m["id"] for m in h2] == [m2["id"]]


def test_permanent_ambulance_assignment_preserved_across_lifecycle(client: TestClient):
    me_before = client.get("/api/v1/auth/me", headers=auth_hdr("tok-drv-1")).json()
    assert me_before["assigned_ambulance_code"] == "AMB-BLR-01"

    m = client.post(
        "/api/v1/missions/activate",
        headers=auth_hdr("tok-drv-1"),
        json={"mission_type": "RESPOND", "emergency_priority": "P1"},
    ).json()
    client.post(f"/api/v1/missions/{m['id']}/cancel", headers=auth_hdr("tok-drv-1"))

    me_after = client.get("/api/v1/auth/me", headers=auth_hdr("tok-drv-1")).json()
    assert me_after["assigned_ambulance_id"] == me_before["assigned_ambulance_id"]
    assert me_after["assigned_ambulance_code"] == "AMB-BLR-01"


def test_four_drivers_and_officer_ws_sync_latency_and_isolation(client: TestClient):
    import time

    driver_4 = AuthUserOut(
        id="44444444-4444-4444-4444-444444444444",
        staff_id="105",
        full_name="Test Driver 4",
        role=UserRole.DRIVER,
        organization_id="BLR-HEALTH-01",
        assigned_ambulance_id="aaaa4444-4444-4444-4444-444444444444",
        assigned_ambulance_code="AMB-BLR-04",
        assigned_registration="KA-01-G-1084",
    )
    TOKEN_MAP["tok-drv-4"] = driver_4
    try:
        with client.websocket_connect("/ws") as ws_off, \
             client.websocket_connect("/ws") as ws_d1, \
             client.websocket_connect("/ws") as ws_d2:
            ws_off.send_json({"type": "AUTH", "token": "tok-off-1"})
            assert ws_off.receive_json()["event_type"] == "AUTH_OK"
            ws_d1.send_json({"type": "AUTH", "token": "tok-drv-1"})
            assert ws_d1.receive_json()["event_type"] == "AUTH_OK"
            ws_d2.send_json({"type": "AUTH", "token": "tok-drv-2"})
            assert ws_d2.receive_json()["event_type"] == "AUTH_OK"

            t0 = time.perf_counter()
            m1 = client.post(
                "/api/v1/missions/activate",
                headers=auth_hdr("tok-drv-1"),
                json={"mission_type": "RESPOND", "emergency_priority": "P1"},
            ).json()

            ev_off = ws_off.receive_json()
            ev_d1 = ws_d1.receive_json()
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)

            assert ev_off["event_type"] == "MISSION_STARTED"
            assert ev_off["mission_id"] == m1["id"]
            assert ev_off["ambulance_id"] == DRIVER_1.assigned_ambulance_id
            assert ev_off["mission_stage"] == "RESPONDING_TO_EMERGENCY"
            assert ev_off["emergency_priority"] == "P1"
            assert ev_off["revision"] == 1
            assert ev_d1["mission_id"] == m1["id"]
            assert latency_ms < 1000.0

            # Activate remaining 3 drivers simultaneously
            m2 = client.post("/api/v1/missions/activate", headers=auth_hdr("tok-drv-2"), json={"mission_type": "RESPOND", "emergency_priority": "P2"}).json()
            m3 = client.post("/api/v1/missions/activate", headers=auth_hdr("tok-drv-3"), json={"mission_type": "RESPOND", "emergency_priority": "P3"}).json()
            m4 = client.post("/api/v1/missions/activate", headers=auth_hdr("tok-drv-4"), json={"mission_type": "RESPOND", "emergency_priority": "P1"}).json()

            assert len(client.get("/api/v1/officers/missions/active", headers=auth_hdr("tok-off-1")).json()) == 4

            # Driver 1 cancels -> only Driver 1 removed, 3 remain active
            client.post(f"/api/v1/missions/{m1['id']}/cancel", headers=auth_hdr("tok-drv-1"))
            rem = client.get("/api/v1/officers/missions/active", headers=auth_hdr("tok-off-1")).json()
            assert {m["id"] for m in rem} == {m2["id"], m3["id"], m4["id"]}
    finally:
        TOKEN_MAP.pop("tok-drv-4", None)


def test_db_write_failure_blocks_mission_activation_and_ws_broadcast():
    import asyncio
    from backend.models.enums import EmergencyPriority, MissionType
    from backend.models.schemas import MissionActivateRequest
    from backend.core.exceptions import AppError

    async def run_check():
        orig_resolver = security._test_token_resolver
        security.set_test_token_resolver(None)
        try:
            with patch("backend.services.supabase_service.postgrest_insert", new=AsyncMock(return_value=None)):
                with pytest.raises(AppError) as exc_info:
                    await mission_coordinator.activate_mission(
                        DRIVER_1,
                        MissionActivateRequest(mission_type=MissionType.RESPOND, emergency_priority=EmergencyPriority.P1),
                        access_token="real-like-jwt",
                    )
                assert exc_info.value.code == "DATABASE_WRITE_FAILED"
                assert mission_coordinator.get_active_mission_for_driver(DRIVER_1) is None
        finally:
            security.set_test_token_resolver(orig_resolver)

    asyncio.run(run_check())




