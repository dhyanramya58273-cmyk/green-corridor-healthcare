"""
Phase J — Dynamic Emergency Priority Modification & Three-Way Audit Tests
Green Corridor (Healthcare) — Bengaluru
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.core import security
from backend.main import app
from backend.models.enums import EmergencyPriority, MissionType, UserRole
from backend.models.schemas import AuthUserOut, MissionActivateRequest
from backend.services import gps_service, routing_service, supabase_service
from backend.services.corridor_advisory_service import corridor_advisory_service
from backend.services.mission_service import mission_coordinator
from backend.services.routing_service import RoadRouteResult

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

DRV_110 = AuthUserOut(
    id="22222222-2222-2222-2222-222222222222",
    staff_id="110",
    full_name="Driver 110",
    role=UserRole.DRIVER,
    organization_id="BLR-HEALTH-01",
    assigned_ambulance_id="bbbb2222-2222-2222-2222-222222222222",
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

HST_001 = AuthUserOut(
    id="77777777-7777-7777-7777-777777777777",
    staff_id="HST-001",
    full_name="Victoria Staff",
    role=UserRole.HOSPITAL_STAFF,
    organization_id="BLR-HEALTH-01",
    assigned_hospital_id="HOSP-BLR-01",
    assigned_hospital_name="Victoria Hospital",
)

HST_002 = AuthUserOut(
    id="88888888-8888-8888-8888-888888888888",
    staff_id="HST-002",
    full_name="Bowring Staff",
    role=UserRole.HOSPITAL_STAFF,
    organization_id="BLR-HEALTH-01",
    assigned_hospital_id="HOSP-BLR-02",
    assigned_hospital_name="Bowring & Lady Curzon Hospital",
)

TOKENS = {
    "tok-109": DRV_109,
    "tok-110": DRV_110,
    "tok-off": OFF_001,
    "tok-h1": HST_001,
    "tok-h2": HST_002,
}


@pytest.fixture(autouse=True)
def setup_phase_j(monkeypatch):
    mission_coordinator.reset_for_tests()
    gps_service.reset_gps_state_for_tests()
    security.set_test_token_resolver(lambda tok: TOKENS.get(tok))

    async def fake_route(origin_lat, origin_lng, dest_lat, dest_lng):
        return RoadRouteResult(
            coordinates=[[origin_lat, origin_lng], [12.968, 77.580], [dest_lat, dest_lng]],
            distance_meters=4200.0,
            duration_seconds=540.0,
            steps=[],
        )

    monkeypatch.setattr(routing_service, "fetch_osrm_road_route", fake_route)
    yield
    security.set_test_token_resolver(None)


@pytest.fixture()
def client():
    return TestClient(app)


def test_dynamic_priority_lifecycle_and_three_way_ws_sync(client: TestClient):
    with (
        client.websocket_connect("/ws") as ws_drv,
        client.websocket_connect("/ws") as ws_off,
        client.websocket_connect("/ws") as ws_h1,
        client.websocket_connect("/ws") as ws_h2,
    ):
        for ws, tok in [(ws_drv, "tok-109"), (ws_off, "tok-off"), (ws_h1, "tok-h1"), (ws_h2, "tok-h2")]:
            ws.send_json({"type": "AUTH", "token": tok})
            assert ws.receive_json()["event_type"] == "AUTH_OK"

        # 1. Stage 1 RESPONDING_TO_EMERGENCY (P3 -> P1 escalation) — NO hospital notified
        m = client.post(
            "/api/v1/missions/activate",
            headers={"Authorization": "Bearer tok-109"},
            json={"mission_type": "RESPOND", "emergency_priority": "P3", "origin_lat": 12.961, "origin_lng": 77.575},
        ).json()
        assert m["emergency_priority"] == "P3"
        assert ws_drv.receive_json()["event_type"] == "MISSION_STARTED"
        assert ws_off.receive_json()["event_type"] == "MISSION_STARTED"

        p1 = client.patch(
            f"/api/v1/missions/{m['id']}/priority",
            headers={"Authorization": "Bearer tok-109"},
            json={"emergency_priority": "P1", "reason": "Patient status critical"},
        )
        assert p1.status_code == 200
        d1 = p1.json()
        assert d1["id"] == m["id"]
        assert d1["mission_code"] == m["mission_code"]
        assert d1["emergency_priority"] == "P1"
        assert d1["started_at"] == m["started_at"]
        assert len(d1["priority_history"]) == 1
        assert d1["priority_history"][0]["previous_priority"] == "P3"
        assert d1["priority_history"][0]["new_priority"] == "P1"

        ev_drv = ws_drv.receive_json()
        ev_off = ws_off.receive_json()
        assert ev_drv["event_type"] == "MISSION_PRIORITY_UPDATED"
        assert ev_off["event_type"] == "MISSION_PRIORITY_UPDATED"
        assert ev_off["payload"]["emergency_priority"] == "P1"

        # 2. AT_EMERGENCY_LOCATION -> TRANSPORTING_PATIENT to HOSP-BLR-01 + Hospital Ack
        assert client.post(f"/api/v1/missions/{m['id']}/emergency-arrived", headers={"Authorization": "Bearer tok-109"}).status_code == 200
        assert ws_drv.receive_json()["event_type"] == "MISSION_STAGE_UPDATED"
        assert ws_off.receive_json()["event_type"] == "MISSION_STAGE_UPDATED"

        # Ingest GPS so Stage 2 computes a road route
        assert client.post(
            "/api/v1/telemetry/gps",
            headers={"Authorization": "Bearer tok-109"},
            json={"latitude": 12.961, "longitude": 77.575, "speed_mps": 9.0, "heading": 0.0, "accuracy_m": 5.0, "recorded_at": datetime.now(timezone.utc).isoformat()},
        ).status_code == 200
        assert ws_drv.receive_json()["event_type"] == "LOCATION_UPDATED"
        assert ws_off.receive_json()["event_type"] == "LOCATION_UPDATED"

        tr = client.post(
            f"/api/v1/missions/{m['id']}/start-transport",
            headers={"Authorization": "Bearer tok-109"},
            json={"destination_hospital_id": "HOSP-BLR-01"},
        )
        assert tr.status_code == 200
        assert ws_drv.receive_json()["event_type"] == "MISSION_STAGE_UPDATED"
        assert ws_off.receive_json()["event_type"] == "MISSION_STAGE_UPDATED"
        assert ws_h1.receive_json()["event_type"] == "MISSION_STAGE_UPDATED"
        if tr.json().get("route"):
            assert ws_drv.receive_json()["event_type"] == "ROUTE_UPDATED"
            assert ws_off.receive_json()["event_type"] == "ROUTE_UPDATED"
            assert ws_h1.receive_json()["event_type"] == "ROUTE_UPDATED"

        ack = client.post(f"/api/v1/hospital/missions/{m['id']}/acknowledge", headers={"Authorization": "Bearer tok-h1"}, json={})
        assert ack.status_code == 200
        assert ws_drv.receive_json()["event_type"] == "HOSPITAL_ACK_UPDATED"
        assert ws_off.receive_json()["event_type"] == "HOSPITAL_ACK_UPDATED"
        assert ws_h1.receive_json()["event_type"] == "HOSPITAL_ACK_UPDATED"

        # 3. Stage 2 TRANSPORTING_PATIENT (P1 -> P2 de-escalation) — H1 notified, H2 isolated, Ack preserved
        p2 = client.patch(
            f"/api/v1/missions/{m['id']}/priority",
            headers={"Authorization": "Bearer tok-109"},
            json={"emergency_priority": "P2", "reason": "Vitals stabilized"},
        )
        assert p2.status_code == 200
        d2 = p2.json()
        assert d2["emergency_priority"] == "P2"
        assert d2["hospital_ack_status"] == "ACKNOWLEDGED"
        assert d2["destination_hospital_id"] == "HOSP-BLR-01"
        assert d2["route"] is not None
        assert len(d2["priority_history"]) == 2

        assert ws_drv.receive_json()["event_type"] == "MISSION_PRIORITY_UPDATED"
        assert ws_off.receive_json()["event_type"] == "MISSION_PRIORITY_UPDATED"
        h1_ev = ws_h1.receive_json()
        assert h1_ev["event_type"] == "MISSION_PRIORITY_UPDATED"
        assert h1_ev["payload"]["emergency_priority"] == "P2"

        # H1 incoming still has exactly 1 mission (no duplicate)
        inc = client.get("/api/v1/hospital/incoming", headers={"Authorization": "Bearer tok-h1"}).json()
        assert len(inc) == 1
        assert inc[0]["emergency_priority"] == "P2"
        assert len(inc[0]["priority_history"]) == 2

        # H2 receives ZERO missions
        assert client.get("/api/v1/hospital/incoming", headers={"Authorization": "Bearer tok-h2"}).json() == []


def test_priority_update_security_and_invalid_states(client: TestClient):
    m = client.post(
        "/api/v1/missions/activate",
        headers={"Authorization": "Bearer tok-109"},
        json={"mission_type": "RESPOND", "emergency_priority": "P2"},
    ).json()

    # Cross-driver rejected (403)
    assert client.patch(
        f"/api/v1/missions/{m['id']}/priority",
        headers={"Authorization": "Bearer tok-110"},
        json={"emergency_priority": "P1"},
    ).status_code == 403

    # Officer & Hospital staff rejected (403)
    assert client.patch(
        f"/api/v1/missions/{m['id']}/priority",
        headers={"Authorization": "Bearer tok-off"},
        json={"emergency_priority": "P1"},
    ).status_code == 403
    assert client.patch(
        f"/api/v1/missions/{m['id']}/priority",
        headers={"Authorization": "Bearer tok-h1"},
        json={"emergency_priority": "P1"},
    ).status_code == 403

    # Invalid priority rejected (422)
    assert client.patch(
        f"/api/v1/missions/{m['id']}/priority",
        headers={"Authorization": "Bearer tok-109"},
        json={"emergency_priority": "P9"},
    ).status_code == 422

    # Cancel mission -> priority change rejected (409)
    assert client.post(f"/api/v1/missions/{m['id']}/cancel", headers={"Authorization": "Bearer tok-109"}, json={}).status_code == 200
    assert client.patch(
        f"/api/v1/missions/{m['id']}/priority",
        headers={"Authorization": "Bearer tok-109"},
        json={"emergency_priority": "P1"},
    ).status_code == 409


@pytest.mark.anyio
async def test_priority_db_write_failure_and_restart_restore(monkeypatch):
    # Activate a mission in test mode
    m = await mission_coordinator.activate_mission(
        DRV_109,
        MissionActivateRequest(
            mission_type=MissionType.RESPOND,
            emergency_priority=EmergencyPriority.P3,
            origin_lat=12.961,
            origin_lng=77.575,
        ),
        access_token="tok-109",
    )
    # Simulate live Supabase RPC failure
    security.set_test_token_resolver(None)

    async def fail_rpc(*args, **kwargs):
        return None

    monkeypatch.setattr(supabase_service, "postgrest_rpc", fail_rpc)
    with pytest.raises(Exception) as exc:
        await mission_coordinator.update_mission_priority(DRV_109, m.id, EmergencyPriority.P1, "Urgent", access_token="live-tok")
    assert getattr(exc.value, "status_code", None) == 503
    # Priority in memory must remain unchanged P3
    assert mission_coordinator._missions_by_id[m.id].emergency_priority.value == "P3"

    # Simulate backend restart & restore from Supabase
    mission_coordinator.reset_for_tests()

    async def fake_select(table, query, access_token=None):
        if table == "missions":
            return [{
                "id": m.id,
                "mission_code": m.mission_code,
                "ambulance_id": DRV_109.assigned_ambulance_id,
                "driver_id": DRV_109.id,
                "organization_id": DRV_109.organization_id,
                "mission_type": "RESPOND",
                "emergency_priority": "P1",
                "mission_stage": "RESPONDING_TO_EMERGENCY",
                "destination_hospital_id": None,
                "status": "ACTIVE",
                "revision": 2,
                "started_at": m.started_at.isoformat(),
            }]
        if table == "mission_priority_history":
            return [{
                "mission_id": m.id,
                "previous_priority": "P3",
                "new_priority": "P1",
                "changed_by_staff_id": "109",
                "changed_at": m.started_at.isoformat(),
                "reason": "Escalated",
            }]
        return []

    monkeypatch.setattr(supabase_service, "postgrest_select", fake_select)
    restored = await mission_coordinator.restore_driver_active_mission(DRV_109, "live-tok")
    assert restored is not None
    assert restored.emergency_priority.value == "P1"
    assert len(restored.priority_history) == 1
    assert restored.priority_history[0].previous_priority.value == "P3"


def test_priority_escalation_recalculates_conflict_arbitration(client: TestClient, monkeypatch):
    from backend.services.camera_vision_service import camera_vision_service

    monkeypatch.setattr(
        camera_vision_service,
        "get_junction_state",
        lambda jid, start_workers=True: {
            "id": jid,
            "camera_available": True,
            "stale": False,
            "queue_clearance_prediction": {
                "available": True,
                "predicted_sec": 12.0,
                "uncertainty_low_sec": 9.0,
                "uncertainty_high_sec": 15.0,
                "model_version": "lgbm-queue-blr-v1.0.0",
            },
            "approaches": {
                d: {
                    "available": True,
                    "stale": False,
                    "stopped": 4,
                    "total_vehicle_count": 6,
                    "classes": {"Cars": 3, "Motorcycles": 1, "Buses": 0, "Trucks": 0},
                    "downstream_occupancy_pct": 25.0,
                }
                for d in ("North", "South", "East", "West")
            },
        },
    )
    # Two ambulances approaching JNC-BLR-02 (Hudson Circle: 12.9669, 77.5872) from South and West (2 fixes -> moving speed)
    from datetime import timedelta
    t0 = (datetime.now(timezone.utc) - timedelta(seconds=2)).isoformat()
    t1 = datetime.now(timezone.utc).isoformat()
    for lat, lng, ts in [(12.96472, 77.5872, t0), (12.96490, 77.5872, t1)]:
        assert client.post(
            "/api/v1/telemetry/gps",
            headers={"Authorization": "Bearer tok-109"},
            json={"latitude": lat, "longitude": lng, "speed_mps": 10.0, "heading": 0.0, "accuracy_m": 5.0, "recorded_at": ts},
        ).status_code == 200
    for lat, lng, ts in [(12.9669, 77.58502, t0), (12.9669, 77.58520, t1)]:
        assert client.post(
            "/api/v1/telemetry/gps",
            headers={"Authorization": "Bearer tok-110"},
            json={"latitude": lat, "longitude": lng, "speed_mps": 10.0, "heading": 90.0, "accuracy_m": 5.0, "recorded_at": ts},
        ).status_code == 200

    m1 = client.post(
        "/api/v1/missions/activate",
        headers={"Authorization": "Bearer tok-109"},
        json={"mission_type": "RESPOND", "emergency_priority": "P3"},
    ).json()
    m2 = client.post(
        "/api/v1/missions/activate",
        headers={"Authorization": "Bearer tok-110"},
        json={"mission_type": "RESPOND", "emergency_priority": "P2"},
    ).json()

    active = mission_coordinator.get_active_missions_for_org("BLR-HEALTH-01")
    fleet = mission_coordinator.get_fleet_snapshot("BLR-HEALTH-01")
    adv_before = corridor_advisory_service.evaluate_corridor_advisories(
        fleet=fleet, active_missions=active, start_camera_workers=False, record_history=False
    )
    by_amb_before = {a["ambulance_code"]: a for a in adv_before["active_advisories"]}
    assert "AMB-BLR-01" in by_amb_before, f"uncertainties={adv_before.get('mission_uncertainties')}"
    assert by_amb_before["AMB-BLR-01"]["state"] == "HOLD"  # P3 yields to P2

    # Escalate AMB-BLR-01 from P3 -> P1
    assert client.patch(
        f"/api/v1/missions/{m1['id']}/priority",
        headers={"Authorization": "Bearer tok-109"},
        json={"emergency_priority": "P1", "reason": "Cardiac arrest"},
    ).status_code == 200

    active_after = mission_coordinator.get_active_missions_for_org("BLR-HEALTH-01")
    fleet_after = mission_coordinator.get_fleet_snapshot("BLR-HEALTH-01")
    adv_after = corridor_advisory_service.evaluate_corridor_advisories(
        fleet=fleet_after, active_missions=active_after, start_camera_workers=False, record_history=False
    )
    by_amb_after = {a["ambulance_code"]: a for a in adv_after["active_advisories"]}
    assert by_amb_after["AMB-BLR-01"]["state"] != "HOLD"
    assert by_amb_after["AMB-BLR-02"]["state"] == "HOLD"
