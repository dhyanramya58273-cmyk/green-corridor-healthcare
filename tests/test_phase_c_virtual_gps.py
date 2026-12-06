"""
Phase C — Virtual GPS Integration & Testing Suite
Green Corridor (Healthcare) — Bengaluru

Verifies:
1. HMAC-SHA256 v2 signing with `is_simulated=True` and tamper rejection when
   `is_simulated` is flipped after signing.
2. OSRM road-geometry polyline interpolation and bearing calculation (non-linear
   road following, not straight-line movement).
3. Four simultaneous independent virtual GPS devices (GPS-001 .. GPS-004)
   preserving permanent driver assignments, Officer WebSocket fleet sync, and
   driver-to-driver isolation.
4. Virtual GPS disconnect -> Smartphone GPS fallback -> 2-fix recovery ->
   stale GPS handling.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient

from backend.core import security
from backend.main import app
from backend.models.enums import GpsSource, UserRole
from backend.models.schemas import AuthUserOut
from backend.services import gps_service
from backend.services.device_service import (
    RegisteredGpsDevice,
    device_registry,
)
from backend.services.mission_service import mission_coordinator
from scripts.dev_gps_device_client import (
    build_signed_telemetry_request,
    compute_bearing_deg,
    interpolate_along_polyline,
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

DRV_045 = AuthUserOut(
    id="33333333-3333-3333-3333-333333333333",
    staff_id="045",
    full_name="Driver 045",
    role=UserRole.DRIVER,
    organization_id="BLR-HEALTH-01",
    assigned_ambulance_id="aaaa3333-3333-3333-3333-333333333333",
    assigned_ambulance_code="AMB-BLR-03",
    assigned_registration="KA-01-G-1083",
    assigned_gps_device_id="GPS-003",
)

DRV_105 = AuthUserOut(
    id="44444444-4444-4444-4444-444444444444",
    staff_id="105",
    full_name="Driver 105",
    role=UserRole.DRIVER,
    organization_id="BLR-HEALTH-01",
    assigned_ambulance_id="aaaa4444-4444-4444-4444-444444444444",
    assigned_ambulance_code="AMB-BLR-04",
    assigned_registration="KA-01-G-1084",
    assigned_gps_device_id="GPS-004",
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
    "tok-045": DRV_045,
    "tok-105": DRV_105,
    "tok-off": OFF_001,
}

TEST_SECRETS = {
    "GPS-001": "test-secret-gps-001-xyz",
    "GPS-002": "test-secret-gps-002-xyz",
    "GPS-003": "test-secret-gps-003-xyz",
    "GPS-004": "test-secret-gps-004-xyz",
}


@pytest.fixture(autouse=True)
def setup_phase_c():
    mission_coordinator.reset_for_tests()
    gps_service.reset_gps_state_for_tests()
    device_registry.reset_for_tests()
    security.set_test_token_resolver(lambda tok: TOKENS.get(tok))
    device_registry.set_test_secrets(TEST_SECRETS)
    for drv, reg in (
        (DRV_109, "KA-01-G-1081"),
        (DRV_102, "KA-01-G-1082"),
        (DRV_045, "KA-01-G-1083"),
        (DRV_105, "KA-01-G-1084"),
    ):
        device_registry.register_device(
            RegisteredGpsDevice(
                device_id=drv.assigned_gps_device_id,
                ambulance_id=drv.assigned_ambulance_id,
                ambulance_code=drv.assigned_ambulance_code,
                vehicle_registration=reg,
            )
        )
    yield
    security.set_test_token_resolver(None)
    device_registry.reset_for_tests()


@pytest.fixture()
def client():
    return TestClient(app)


def test_virtual_gps_hmac_v2_and_tamper_rejection(client: TestClient):
    headers, body = build_signed_telemetry_request(
        device_id="GPS-001",
        secret=TEST_SECRETS["GPS-001"],
        latitude=12.9345,
        longitude=77.6101,
        speed_kmh=42.0,
        heading=90.0,
        sequence_number=1,
        is_simulated=True,
    )
    resp = client.post("/api/v1/devices/telemetry", headers=headers, json=body)
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_simulated"] is True
    assert data["gps_source"] == GpsSource.DEDICATED_VEHICLE_GPS.value
    assert data["ambulance_id"] == DRV_109.assigned_ambulance_id

    # Tampering `is_simulated` after signing must fail HMAC verification
    tampered = dict(body)
    tampered["is_simulated"] = False
    tampered["sequence_number"] = 2
    resp_tampered = client.post("/api/v1/devices/telemetry", headers=headers, json=tampered)
    assert resp_tampered.status_code == 401


def test_osrm_polyline_interpolation_follows_road_bends():
    # L-shaped road geometry: North 500m then East 500m (clearly non-straight-line)
    coords = [
        [12.9300, 77.6100],
        [12.9345, 77.6100],  # ~500m North
        [12.9345, 77.6146],  # ~500m East
    ]
    lat1, lng1, hdg1, done1 = interpolate_along_polyline(coords, 250.0)
    assert not done1
    assert abs(lng1 - 77.6100) < 1e-4  # still on northbound leg
    assert 12.9300 < lat1 < 12.9345
    assert hdg1 < 15.0 or hdg1 > 345.0  # heading North (~0 deg)

    lat2, lng2, hdg2, done2 = interpolate_along_polyline(coords, 750.0)
    assert not done2
    assert abs(lat2 - 12.9345) < 1e-4  # now on eastbound leg
    assert 77.6100 < lng2 < 77.6146
    assert 75.0 <= hdg2 <= 105.0  # heading East (~90 deg)

    _, _, _, done_end = interpolate_along_polyline(coords, 5000.0)
    assert done_end
    assert round(compute_bearing_deg(12.9300, 77.6100, 12.9345, 77.6100), 0) == 0.0


def test_four_independent_virtual_gps_devices_and_officer_ws_sync(client: TestClient):
    positions = {
        "GPS-001": (12.9345, 77.6101, 15.0),
        "GPS-002": (12.9716, 77.5946, 90.0),
        "GPS-003": (12.9141, 77.6412, 180.0),
        "GPS-004": (13.0068, 77.5696, 270.0),
    }

    with client.websocket_connect("/ws") as ws_off:
        ws_off.send_json({"type": "AUTH", "token": "tok-off"})
        assert ws_off.receive_json()["event_type"] == "AUTH_OK"

        for dev_id, (lat, lng, hdg) in positions.items():
            headers, body = build_signed_telemetry_request(
                device_id=dev_id,
                secret=TEST_SECRETS[dev_id],
                latitude=lat,
                longitude=lng,
                speed_kmh=44.0,
                heading=hdg,
                sequence_number=1,
                is_simulated=True,
            )
            r = client.post("/api/v1/devices/telemetry", headers=headers, json=body)
            assert r.status_code == 200

        seen_ambulances = {}
        for _ in range(8):
            ev = ws_off.receive_json()
            if ev.get("event_type") == "LOCATION_UPDATED":
                seen_ambulances[ev["ambulance_id"]] = ev["payload"]
            if len(seen_ambulances) == 4:
                break

        expected_ids = {
            DRV_109.assigned_ambulance_id,
            DRV_102.assigned_ambulance_id,
            DRV_045.assigned_ambulance_id,
            DRV_105.assigned_ambulance_id,
        }
        assert set(seen_ambulances.keys()) == expected_ids
        for amb_id, payload in seen_ambulances.items():
            assert payload["is_simulated"] is True
            assert payload["gps_source"] == GpsSource.DEDICATED_VEHICLE_GPS.value

    # Verify Driver isolation & source status label
    st_109 = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-109"}).json()
    st_102 = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-102"}).json()
    assert st_109["ambulance_id"] == DRV_109.assigned_ambulance_id
    assert st_109["is_simulated"] is True
    assert st_109["status_label"] == "Vehicle GPS (Simulated)"
    assert st_102["ambulance_id"] == DRV_102.assigned_ambulance_id
    assert st_102["is_simulated"] is True


def test_virtual_gps_disconnect_fallback_and_2fix_recovery(client: TestClient):
    now = datetime.now(timezone.utc)
    # 1. Virtual dedicated GPS active
    h1, b1 = build_signed_telemetry_request(
        device_id="GPS-001",
        secret=TEST_SECRETS["GPS-001"],
        latitude=12.9345,
        longitude=77.6101,
        speed_kmh=40.0,
        heading=45.0,
        sequence_number=1,
        recorded_at=now,
        is_simulated=True,
    )
    assert client.post("/api/v1/devices/telemetry", headers=h1, json=b1).status_code == 200
    st_init = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-109"}).json()
    assert st_init["active_gps_source"] == GpsSource.DEDICATED_VEHICLE_GPS.value
    assert st_init["is_simulated"] is True
    assert st_init["status_label"] == "Vehicle GPS (Simulated)"

    # 2. Simulate dedicated GPS becoming stale (> dedicated_gps_stale_sec) + Smartphone fallback
    ded_pkt = gps_service._latest_by_source[(DRV_109.assigned_ambulance_id, GpsSource.DEDICATED_VEHICLE_GPS)]
    gps_service._latest_by_source[(DRV_109.assigned_ambulance_id, GpsSource.DEDICATED_VEHICLE_GPS)] = ded_pkt.model_copy(
        update={"recorded_at": now - timedelta(seconds=35)}
    )
    r_phone = client.post(
        "/api/v1/telemetry/gps",
        headers={"Authorization": "Bearer tok-109"},
        json={
            "latitude": 12.9350,
            "longitude": 77.6105,
            "speed_mps": 10.5,
            "accuracy_m": 8.0,
            "gps_source": "SMARTPHONE_GPS",
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert r_phone.status_code == 200
    st_fallback = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-109"}).json()
    assert st_fallback["active_gps_source"] == GpsSource.SMARTPHONE_GPS.value
    assert st_fallback["is_simulated"] is False
    assert st_fallback["status_label"] == "Phone GPS"

    # 3. Virtual GPS resumes: 1st fix stays on Phone GPS, 2nd consecutive valid fix recovers
    h2, b2 = build_signed_telemetry_request(
        device_id="GPS-001",
        secret=TEST_SECRETS["GPS-001"],
        latitude=12.9352,
        longitude=77.6107,
        speed_kmh=42.0,
        heading=45.0,
        sequence_number=2,
        recorded_at=now + timedelta(seconds=2),
        is_simulated=True,
    )
    assert client.post("/api/v1/devices/telemetry", headers=h2, json=b2).status_code == 200
    st_mid = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-109"}).json()
    assert st_mid["active_gps_source"] == GpsSource.SMARTPHONE_GPS.value

    h3, b3 = build_signed_telemetry_request(
        device_id="GPS-001",
        secret=TEST_SECRETS["GPS-001"],
        latitude=12.9354,
        longitude=77.6109,
        speed_kmh=42.0,
        heading=45.0,
        sequence_number=3,
        recorded_at=now + timedelta(seconds=4),
        is_simulated=True,
    )
    assert client.post("/api/v1/devices/telemetry", headers=h3, json=b3).status_code == 200
    st_recovered = client.get("/api/v1/telemetry/gps/status", headers={"Authorization": "Bearer tok-109"}).json()
    assert st_recovered["active_gps_source"] == GpsSource.DEDICATED_VEHICLE_GPS.value
    assert st_recovered["is_simulated"] is True
    assert st_recovered["status_label"] == "Vehicle GPS (Simulated)"
