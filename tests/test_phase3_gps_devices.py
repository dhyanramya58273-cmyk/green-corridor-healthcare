"""
Phase 3 Dedicated Vehicle GPS Integration Test Suite — Green Corridor (Healthcare)
Tests HMAC-SHA256 v2 authentication, replay/tamper/revocation protection,
per-ambulance GPS source manager (Primary Dedicated + Fallback Smartphone + Recovery),
WebSocket synchronization, and cross-driver isolation.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient

from backend.core import security
from backend.main import app
from backend.models.enums import GpsSource, GpsState, UserRole
from backend.models.schemas import AuthUserOut, DeviceTelemetryIn
from backend.services import gps_service
from backend.services.device_service import (
    GpsDeviceRegistry,
    RegisteredGpsDevice,
    device_registry,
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

TOKENS = {
    "tok-109": DRV_109,
    "tok-102": DRV_102,
    "tok-off": OFF_001,
}

TEST_SECRETS = {
    "GPS-001": "test-secret-gps-001-xyz",
    "GPS-002": "test-secret-gps-002-xyz",
}


@pytest.fixture(autouse=True)
def setup_phase3():
    mission_coordinator.reset_for_tests()
    gps_service.reset_gps_state_for_tests()
    device_registry.reset_for_tests()
    security.set_test_token_resolver(lambda tok: TOKENS.get(tok))
    device_registry.set_test_secrets(TEST_SECRETS)
    device_registry.register_device(
        RegisteredGpsDevice(
            device_id="GPS-001",
            ambulance_id=DRV_109.assigned_ambulance_id,
            ambulance_code="AMB-BLR-01",
            vehicle_registration="KA-01-G-1081",
        )
    )
    device_registry.register_device(
        RegisteredGpsDevice(
            device_id="GPS-002",
            ambulance_id=DRV_102.assigned_ambulance_id,
            ambulance_code="AMB-BLR-02",
            vehicle_registration="KA-01-G-1082",
        )
    )
    yield
    security.set_test_token_resolver(None)
    device_registry.reset_for_tests()


@pytest.fixture()
def client():
    return TestClient(app)


def sign_payload(device_id: str, secret: str, seq: int, lat: float = 12.9716, lng: float = 77.5946, speed: float = 32.0, dt: datetime | None = None):
    ts = dt or datetime.now(timezone.utc)
    model = DeviceTelemetryIn(
        device_id=device_id,
        latitude=lat,
        longitude=lng,
        speed_kmh=speed,
        heading=90.0,
        fix_valid=True,
        hdop=1.2,
        recorded_at=ts,
        sequence_number=seq,
        firmware_version="gc-hc-esp32-3.0.0",
    )
    sig = GpsDeviceRegistry.compute_hmac_v2(model, secret)
    return model.model_dump(mode="json"), {
        "X-Device-Id": device_id,
        "X-Signature": sig,
        "X-Signature-Format": "v2",
    }


def test_valid_device_telemetry_and_no_auto_mission(client: TestClient):
    body, hdrs = sign_payload("GPS-001", TEST_SECRETS["GPS-001"], seq=1)
    r = client.post("/api/v1/devices/telemetry", json=body, headers=hdrs)
    assert r.status_code == 200
    data = r.json()
    assert data["ambulance_id"] == DRV_109.assigned_ambulance_id
    assert data["gps_source"] == "DEDICATED_VEHICLE_GPS"

    # Dedicated GPS must NEVER automatically activate an emergency mission
    active = client.get("/api/v1/officers/missions/active", headers={"Authorization": "Bearer tok-off"}).json()
    assert active == []


def test_invalid_secret_tampering_replay_unknown_and_revoked_device(client: TestClient):
    # Invalid secret
    body, hdrs = sign_payload("GPS-001", "wrong-secret", seq=1)
    assert client.post("/api/v1/devices/telemetry", json=body, headers=hdrs).status_code == 401

    # Tampered payload after signing
    body, hdrs = sign_payload("GPS-001", TEST_SECRETS["GPS-001"], seq=1)
    body["latitude"] = 12.9999
    assert client.post("/api/v1/devices/telemetry", json=body, headers=hdrs).status_code == 401

    # Header mismatch / incorrect device identity
    body, hdrs = sign_payload("GPS-001", TEST_SECRETS["GPS-001"], seq=1)
    hdrs["X-Device-Id"] = "GPS-002"
    assert client.post("/api/v1/devices/telemetry", json=body, headers=hdrs).status_code == 401

    # Valid seq=1 then replay seq=1 -> 409 REPLAY_DETECTED
    body, hdrs = sign_payload("GPS-001", TEST_SECRETS["GPS-001"], seq=1)
    assert client.post("/api/v1/devices/telemetry", json=body, headers=hdrs).status_code == 200
    assert client.post("/api/v1/devices/telemetry", json=body, headers=hdrs).status_code == 409

    # Unknown device
    body_u, hdrs_u = sign_payload("GPS-999", "any", seq=1)
    assert client.post("/api/v1/devices/telemetry", json=body_u, headers=hdrs_u).status_code == 401

    # Revoked device
    device_registry.revoke_device("GPS-001")
    body2, hdrs2 = sign_payload("GPS-001", TEST_SECRETS["GPS-001"], seq=2)
    assert client.post("/api/v1/devices/telemetry", json=body2, headers=hdrs2).status_code == 403


def test_out_of_order_telemetry_rejected(client: TestClient):
    now = datetime.now(timezone.utc)
    b1, h1 = sign_payload("GPS-001", TEST_SECRETS["GPS-001"], seq=1, dt=now)
    assert client.post("/api/v1/devices/telemetry", json=b1, headers=h1).status_code == 200

    older = now - timedelta(seconds=5)
    b2, h2 = sign_payload("GPS-001", TEST_SECRETS["GPS-001"], seq=2, dt=older)
    assert client.post("/api/v1/devices/telemetry", json=b2, headers=h2).status_code == 422


def test_gps_source_selection_fallback_and_recovery(client: TestClient):
    now = datetime.now(timezone.utc)

    # 1. Dedicated GPS active -> Vehicle GPS selected
    b1, h1 = sign_payload("GPS-001", TEST_SECRETS["GPS-001"], seq=1, dt=now)
    assert client.post("/api/v1/devices/telemetry", json=b1, headers=h1).status_code == 200
    st1 = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-109"}).json()
    assert st1["active_gps_source"] == "DEDICATED_VEHICLE_GPS"
    assert st1["status_label"] == "Vehicle GPS"
    assert st1["device_connected"] is True

    # 2. Simulate dedicated GPS becoming stale + smartphone GPS arriving -> Phone GPS fallback
    ded_pkt = gps_service._latest_by_source[(DRV_109.assigned_ambulance_id, GpsSource.DEDICATED_VEHICLE_GPS)]
    gps_service._latest_by_source[(DRV_109.assigned_ambulance_id, GpsSource.DEDICATED_VEHICLE_GPS)] = ded_pkt.model_copy(
        update={"recorded_at": now - timedelta(seconds=35)}
    )
    r_phn = client.post(
        "/api/v1/telemetry/gps",
        headers={"Authorization": "Bearer tok-109"},
        json={
            "latitude": 12.9720,
            "longitude": 77.5950,
            "speed_mps": 8.0,
            "accuracy_m": 10.0,
            "gps_source": "SMARTPHONE_GPS",
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert r_phn.status_code == 200
    st2 = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-109"}).json()
    assert st2["active_gps_source"] == "SMARTPHONE_GPS"
    assert st2["status_label"] == "Phone GPS"

    # 3. Dedicated GPS sends 1st recovery fix -> still stays on Phone GPS (hysteresis prevents flapping)
    b2, h2 = sign_payload("GPS-001", TEST_SECRETS["GPS-001"], seq=2, lat=12.9721, lng=77.5951, dt=now + timedelta(seconds=2))
    assert client.post("/api/v1/devices/telemetry", json=b2, headers=h2).status_code == 200
    st3 = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-109"}).json()
    assert st3["active_gps_source"] == "SMARTPHONE_GPS"

    # 4. Dedicated GPS sends 2nd consecutive fix -> switches back to Vehicle GPS
    b3, h3 = sign_payload("GPS-001", TEST_SECRETS["GPS-001"], seq=3, lat=12.9722, lng=77.5952, dt=now + timedelta(seconds=4))
    assert client.post("/api/v1/devices/telemetry", json=b3, headers=h3).status_code == 200
    st4 = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-109"}).json()
    assert st4["active_gps_source"] == "DEDICATED_VEHICLE_GPS"
    assert st4["status_label"] == "Vehicle GPS"


def test_officer_ws_sync_from_dedicated_device_and_driver_isolation(client: TestClient):
    with client.websocket_connect("/ws") as ws_off, client.websocket_connect("/ws") as ws_102:
        ws_off.send_json({"type": "AUTH", "token": "tok-off"})
        assert ws_off.receive_json()["event_type"] == "AUTH_OK"
        ws_102.send_json({"type": "AUTH", "token": "tok-102"})
        assert ws_102.receive_json()["event_type"] == "AUTH_OK"

        # Driver 109 activates mission
        m = client.post(
            "/api/v1/missions/activate",
            headers={"Authorization": "Bearer tok-109"},
            json={"mission_type": "RESPOND", "emergency_priority": "P1"},
        ).json()
        assert ws_off.receive_json()["event_type"] == "MISSION_STARTED"

        # Dedicated tracker GPS-001 sends location -> Officer receives LOCATION_UPDATED
        b1, h1 = sign_payload("GPS-001", TEST_SECRETS["GPS-001"], seq=1, lat=12.9750, lng=77.5980)
        assert client.post("/api/v1/devices/telemetry", json=b1, headers=h1).status_code == 200
        ev = ws_off.receive_json()
        assert ev["event_type"] == "LOCATION_UPDATED"
        assert ev["ambulance_id"] == DRV_109.assigned_ambulance_id
        assert ev["payload"]["gps_source"] == "DEDICATED_VEHICLE_GPS"

        # Driver 102 cannot read Driver 109's GPS status (only sees their own AMB-BLR-02)
        st_102 = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-102"}).json()
        assert st_102["ambulance_id"] == DRV_102.assigned_ambulance_id
        assert st_102["assigned_device_id"] == "GPS-002"
        assert st_102["device_connected"] is False

        # Cancel mission cleans up active mission while preserving GPS-001 assignment
        client.post(f"/api/v1/missions/{m['id']}/cancel", headers={"Authorization": "Bearer tok-109"})
        st_109 = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-109"}).json()
        assert st_109["assigned_device_id"] == "GPS-001"
