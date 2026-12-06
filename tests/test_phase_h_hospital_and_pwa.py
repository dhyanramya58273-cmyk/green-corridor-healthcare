"""
Phase H — Hospital Application, Three-Way Synchronization & Driver PWA Tests
Green Corridor (Healthcare) — Bengaluru
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.core import security
from backend.main import app
from backend.models.enums import HospitalAckStatus, HospitalReadinessStatus, MissionStage, UserRole
from backend.models.schemas import AuthUserOut
from backend.services import gps_service
from backend.services.hospital_state_service import hospital_state_service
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

HOSP_STAFF_01 = AuthUserOut(
    id="77777777-1111-1111-1111-111111111111",
    staff_id="HSP-01",
    full_name="Victoria Reception",
    role=UserRole.HOSPITAL_STAFF,
    organization_id="BLR-HEALTH-01",
    assigned_hospital_id="HOSP-BLR-01",
    assigned_hospital_name="Victoria Hospital",
)

HOSP_STAFF_02 = AuthUserOut(
    id="77777777-2222-2222-2222-222222222222",
    staff_id="HSP-02",
    full_name="Bowring Reception",
    role=UserRole.HOSPITAL_STAFF,
    organization_id="BLR-HEALTH-01",
    assigned_hospital_id="HOSP-BLR-02",
    assigned_hospital_name="Bowring and Lady Curzon Hospital",
)

TOKENS = {
    "tok-109": DRV_109,
    "tok-102": DRV_102,
    "tok-off": OFF_001,
    "tok-h1": HOSP_STAFF_01,
    "tok-h2": HOSP_STAFF_02,
}


@pytest.fixture(autouse=True)
def setup_phase_h():
    mission_coordinator.reset_for_tests()
    gps_service.reset_gps_state_for_tests()
    hospital_state_service.reset_for_tests()
    security.set_test_token_resolver(lambda tok: TOKENS.get(tok))
    yield
    security.set_test_token_resolver(None)


@pytest.fixture()
def client():
    return TestClient(app)


def test_hospital_rbac_and_cross_hospital_isolation(client: TestClient):
    # Driver & Officer blocked from hospital staff endpoints
    assert client.get("/api/v1/hospital/overview", headers={"Authorization": "Bearer tok-109"}).status_code == 403
    assert client.get("/api/v1/hospital/overview", headers={"Authorization": "Bearer tok-off"}).status_code == 403

    # Hospital staff blocked from officer, camera, and driver mission endpoints
    assert client.get("/api/v1/officers/fleet", headers={"Authorization": "Bearer tok-h1"}).status_code == 403
    assert client.get("/api/v1/cameras/videos", headers={"Authorization": "Bearer tok-h1"}).status_code == 403
    assert client.get("/api/v1/missions/active/me", headers={"Authorization": "Bearer tok-h1"}).status_code == 403

    # Unassigned hospital staff token rejected
    no_hosp = AuthUserOut(id="x", staff_id="HSP-X", full_name="X", role=UserRole.HOSPITAL_STAFF, organization_id="BLR-HEALTH-01")
    TOKENS["tok-hx"] = no_hosp
    try:
        assert client.get("/api/v1/hospital/overview", headers={"Authorization": "Bearer tok-hx"}).status_code == 403
    finally:
        TOKENS.pop("tok-hx", None)


def test_three_way_sync_ack_destination_change_and_handover(client: TestClient):
    # Stage 1 (RESPOND) + Hospital preview must NOT notify any hospital
    r_s1 = client.post(
        "/api/v1/missions/activate",
        headers={"Authorization": "Bearer tok-109"},
        json={"mission_type": "RESPOND", "emergency_priority": "P1"},
    )
    assert r_s1.status_code == 201
    m_id = r_s1.json()["id"]

    assert client.get("/api/v1/hospital/incoming", headers={"Authorization": "Bearer tok-h1"}).json() == []
    assert client.get("/api/v1/hospital/incoming", headers={"Authorization": "Bearer tok-h2"}).json() == []

    # Connect 3-way WebSockets (Driver 109, Officer, Hospital 1, Hospital 2)
    with (
        client.websocket_connect("/ws") as ws_drv,
        client.websocket_connect("/ws") as ws_off,
        client.websocket_connect("/ws") as ws_h1,
        client.websocket_connect("/ws") as ws_h2,
    ):
        ws_drv.send_json({"type": "AUTH", "token": "tok-109"})
        ws_off.send_json({"type": "AUTH", "token": "tok-off"})
        ws_h1.send_json({"type": "AUTH", "token": "tok-h1"})
        ws_h2.send_json({"type": "AUTH", "token": "tok-h2"})
        assert ws_drv.receive_json()["event_type"] == "AUTH_OK"
        assert ws_off.receive_json()["event_type"] == "AUTH_OK"
        assert ws_h1.receive_json()["event_type"] == "AUTH_OK"
        assert ws_h2.receive_json()["event_type"] == "AUTH_OK"

        # Transition to Stage 2 (TRANSPORT to HOSP-BLR-01)
        r_tr = client.post(
            f"/api/v1/missions/{m_id}/start-transport",
            headers={"Authorization": "Bearer tok-109"},
            json={"destination_hospital_id": "HOSP-BLR-01"},
        )
        assert r_tr.status_code == 200
        assert ws_h1.receive_json()["event_type"] == "MISSION_STAGE_UPDATED"
        assert ws_off.receive_json()["event_type"] == "MISSION_STAGE_UPDATED"
        assert ws_drv.receive_json()["event_type"] == "MISSION_STAGE_UPDATED"

        # H1 sees incoming ambulance; H2 sees nothing and cannot acknowledge H1's mission
        inc_h1 = client.get("/api/v1/hospital/incoming", headers={"Authorization": "Bearer tok-h1"}).json()
        assert len(inc_h1) == 1
        assert inc_h1[0]["ambulance_code"] == "AMB-BLR-01"
        assert client.get("/api/v1/hospital/incoming", headers={"Authorization": "Bearer tok-h2"}).json() == []
        assert client.post(f"/api/v1/hospital/missions/{m_id}/acknowledge", headers={"Authorization": "Bearer tok-h2"}).status_code == 403

        # H1 acknowledges -> Driver & Officer receive HOSPITAL_ACK_UPDATED
        r_ack = client.post(f"/api/v1/hospital/missions/{m_id}/acknowledge", headers={"Authorization": "Bearer tok-h1"})
        assert r_ack.status_code == 200
        assert r_ack.json()["hospital_ack_status"] == HospitalAckStatus.ACKNOWLEDGED.value
        assert ws_drv.receive_json()["event_type"] == "HOSPITAL_ACK_UPDATED"
        assert ws_off.receive_json()["event_type"] == "HOSPITAL_ACK_UPDATED"
        assert ws_h1.receive_json()["event_type"] == "HOSPITAL_ACK_UPDATED"

        # Destination change to HOSP-BLR-02 -> H1 receives withdrawal, H2 receives incoming
        r_chg = client.post(
            f"/api/v1/missions/{m_id}/change-destination",
            headers={"Authorization": "Bearer tok-109"},
            json={"destination_hospital_id": "HOSP-BLR-02"},
        )
        assert r_chg.status_code == 200
        ev_h1_w = ws_h1.receive_json()
        assert ev_h1_w["event_type"] == "HOSPITAL_INCOMING_UPDATED"
        assert ev_h1_w["payload"]["withdrawn"] is True
        ev_h2_in = ws_h2.receive_json()
        assert ev_h2_in["event_type"] == "HOSPITAL_INCOMING_UPDATED"
        assert client.get("/api/v1/hospital/incoming", headers={"Authorization": "Bearer tok-h1"}).json() == []
        assert len(client.get("/api/v1/hospital/incoming", headers={"Authorization": "Bearer tok-h2"}).json()) == 1

        # Driver confirms hospital arrival -> route cleared immediately, removed from incoming, preserved in history
        r_comp = client.post(f"/api/v1/missions/{m_id}/complete", headers={"Authorization": "Bearer tok-109"})
        assert r_comp.status_code == 200
        assert r_comp.json()["route"] is None
        assert r_comp.json()["hospital_arrival_at"] is not None
        assert client.get("/api/v1/hospital/incoming", headers={"Authorization": "Bearer tok-h2"}).json() == []

        # H2 confirms distinct patient handover event after physical arrival
        r_ho = client.post(f"/api/v1/hospital/missions/{m_id}/handover", headers={"Authorization": "Bearer tok-h2"})
        assert r_ho.status_code == 200
        assert r_ho.json()["hospital_ack_status"] == HospitalAckStatus.HANDOVER_CONFIRMED.value
        assert r_ho.json()["patient_handover_at"] is not None


def test_multiple_incoming_ambulances_and_availability_reporting(client: TestClient):
    # Default availability must be Not reported (never fabricated)
    av0 = client.get("/api/v1/hospital/availability", headers={"Authorization": "Bearer tok-h1"}).json()
    assert av0["emergency_readiness"] == HospitalReadinessStatus.NOT_REPORTED.value
    assert av0["readiness_label"] == "Not reported"
    assert av0["available_beds"] is None

    # Hospital staff updates readiness & beds -> Officer /api/v1/officers/hospitals reflects it
    r_upd = client.put(
        "/api/v1/hospital/availability",
        headers={"Authorization": "Bearer tok-h1"},
        json={"emergency_readiness": "READY", "available_beds": 6, "icu_beds_available": 2},
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["available_beds"] == 6

    # Two ambulances simultaneously transporting to HOSP-BLR-01
    client.post(
        "/api/v1/missions/activate",
        headers={"Authorization": "Bearer tok-109"},
        json={"mission_type": "TRANSPORT", "emergency_priority": "P1", "destination_hospital_id": "HOSP-BLR-01"},
    )
    client.post(
        "/api/v1/missions/activate",
        headers={"Authorization": "Bearer tok-102"},
        json={"mission_type": "TRANSPORT", "emergency_priority": "P2", "destination_hospital_id": "HOSP-BLR-01"},
    )
    inc = client.get("/api/v1/hospital/incoming", headers={"Authorization": "Bearer tok-h1"}).json()
    assert {i["ambulance_code"] for i in inc} == {"AMB-BLR-01", "AMB-BLR-02"}

    off_hosps = client.get("/api/v1/officers/hospitals", headers={"Authorization": "Bearer tok-off"}).json()
    h1_off = next(h for h in off_hosps if h["id"] == "HOSP-BLR-01")
    assert h1_off["incoming_ambulance_count"] == 2
    assert h1_off["availability"]["available_beds"] == 6


def test_driver_pwa_manifest_and_safe_service_worker(client: TestClient):
    m = client.get("/driver/manifest.webmanifest")
    assert m.status_code == 200
    mj = m.json()
    assert mj["display"] == "standalone"
    assert mj["start_url"] == "/driver"

    sw = client.get("/driver/sw.js")
    assert sw.status_code == 200
    assert "/api/" in sw.text and "/ws" in sw.text
    assert client.get("/hospital").status_code == 200


def test_standardized_10_active_hospitals_and_routing_across_interfaces(client: TestClient):
    expected_ids = [
        "HOSP-BLR-01",
        "HOSP-BLR-02",
        "HOSP-BLR-03",
        "HOSP-BLR-04",
        "HOSP-BLR-05",
        "HOSP-BLR-06",
        "HOSP-BLR-07",
        "HOSP-BLR-08",
        "HOSP-BLR-10",
        "HOSP-BLR-12",
    ]
    r_drv = client.get("/api/v1/hospitals", headers={"Authorization": "Bearer tok-109"})
    assert r_drv.status_code == 200
    drv_hosps = r_drv.json()
    assert [h["id"] for h in drv_hosps] == expected_ids

    r_off = client.get("/api/v1/officers/hospitals", headers={"Authorization": "Bearer tok-off"})
    assert r_off.status_code == 200
    assert [h["id"] for h in r_off.json()] == expected_ids

    # Deactivated hospitals must not be selectable for new routes or missions
    assert client.post(
        "/api/v1/routing/preview",
        headers={"Authorization": "Bearer tok-109"},
        json={"hospital_id": "HOSP-BLR-09", "origin_lat": 12.9716, "origin_lng": 77.5946},
    ).status_code == 404
    assert client.post(
        "/api/v1/routing/preview",
        headers={"Authorization": "Bearer tok-109"},
        json={"hospital_id": "HOSP-BLR-11", "origin_lat": 12.9716, "origin_lng": 77.5946},
    ).status_code == 404

    # All 10 active hospitals support route preview & distance/ETA calculation
    for hid in expected_ids:
        prev = client.post(
            "/api/v1/routing/preview",
            headers={"Authorization": "Bearer tok-109"},
            json={"hospital_id": hid, "origin_lat": 12.9716, "origin_lng": 77.5946},
        )
        assert prev.status_code == 200
        body = prev.json()
        assert body["distance_km"] > 0
        assert body["eta_minutes"] >= 1
        assert len(body["coordinates"]) >= 2


def test_hospital_staff_auth_mapping_and_provisioning_errors(client: TestClient, monkeypatch):
    from unittest.mock import AsyncMock
    from backend.core.exceptions import AppError
    from backend.services import supabase_service as supa

    # 1. Verify HST-001 maps to hst-001@greencorridor.local
    assert supa.staff_id_to_auth_email("HST-001") == "hst-001@greencorridor.local"

    # Disable test token resolver so real resolve_user_from_token -> fetch_user_profile_and_assignment runs
    security.set_test_token_resolver(None)

    class FakeResp:
        def __init__(self, status_code: int, data):
            self.status_code = status_code
            self._data = data
        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, responses):
            self._responses = responses
        async def get(self, url, headers=None):
            for key, resp in self._responses.items():
                if key in url:
                    return resp
            return FakeResp(404, {})

    from dataclasses import replace as dc_replace
    monkeypatch.setattr(
        supa,
        "settings",
        dc_replace(supa.settings, supabase_url="https://offline-mock.supabase.co", supabase_anon_key="offline-mock-anon-key"),
    )
    monkeypatch.setattr(supa, "sign_in_with_password", AsyncMock(return_value={
        "access_token": "real-jwt-shape",
        "refresh_token": "ref-1",
        "expires_in": 3600,
        "user": {"id": "77777777-1111-1111-1111-111111111111"},
    }))

    # 2. Empty profiles -> 403 ACCOUNT_NOT_PROVISIONED
    monkeypatch.setattr(supa, "get_http_client", lambda: FakeClient({
        "/rest/v1/profiles": FakeResp(200, []),
    }))
    r_empty = client.post("/api/v1/auth/login", json={
        "staff_id": "HST-001", "password": "secret", "hospital_id": "HOSP-BLR-01",
    })
    assert r_empty.status_code == 403
    assert r_empty.json()["error"]["code"] == "ACCOUNT_NOT_PROVISIONED"

    # 3. HOSPITAL_STAFF with valid profile + hospital_staff_assignments (no ambulance assignment!) succeeds
    monkeypatch.setattr(supa, "get_http_client", lambda: FakeClient({
        "/rest/v1/profiles": FakeResp(200, [{
            "id": "77777777-1111-1111-1111-111111111111",
            "staff_id": "HST-001",
            "full_name": "Victoria Reception",
            "role": "HOSPITAL_STAFF",
            "organization_id": "BLR-HEALTH-01",
            "is_active": True,
        }]),
        "/rest/v1/hospital_staff_assignments": FakeResp(200, [{"hospital_id": "HOSP-BLR-01"}]),
    }))
    r_ok = client.post("/api/v1/auth/login", json={
        "staff_id": "HST-001", "password": "secret", "hospital_id": "HOSP-BLR-01",
    })
    assert r_ok.status_code == 200
    assert r_ok.json()["user"]["assigned_hospital_id"] == "HOSP-BLR-01"

    # 4. Wrong hospital selected -> 403 HOSPITAL_MISMATCH
    r_mismatch = client.post("/api/v1/auth/login", json={
        "staff_id": "HST-001", "password": "secret", "hospital_id": "HOSP-BLR-02",
    })
    assert r_mismatch.status_code == 403
    assert r_mismatch.json()["error"]["code"] == "HOSPITAL_MISMATCH"

    # 5. PostgREST error on hospital_staff_assignments -> 503 DATABASE_UNAVAILABLE (not ACCOUNT_NOT_PROVISIONED)
    monkeypatch.setattr(supa, "get_http_client", lambda: FakeClient({
        "/rest/v1/profiles": FakeResp(200, [{
            "id": "77777777-1111-1111-1111-111111111111",
            "staff_id": "HST-001",
            "full_name": "Victoria Reception",
            "role": "HOSPITAL_STAFF",
            "organization_id": "BLR-HEALTH-01",
            "is_active": True,
        }]),
        "/rest/v1/hospital_staff_assignments": FakeResp(403, {"code": "42501"}),
    }))
    r_db_err = client.post("/api/v1/auth/login", json={
        "staff_id": "HST-001", "password": "secret", "hospital_id": "HOSP-BLR-01",
    })
    assert r_db_err.status_code == 503
    assert r_db_err.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
