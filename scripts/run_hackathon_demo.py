"""
Repeatable Hackathon Demonstration Script — Green Corridor (Healthcare) | Bengaluru

Demonstrates the end-to-end 3-way workflow using standard authenticated REST
endpoints and HMAC-SHA256 virtual GPS telemetry (never bypasses auth/RLS):
  1. Driver 1 Stage 1 destination-free emergency (P3) + virtual GPS
  2. Officer predictive junction advisory + LightGBM queue clearance + simulated signal
  3. Multi-ambulance conflict + dynamic priority escalation (P3 -> P1)
  4. Scene arrival -> Stage 2 hospital selection -> Hospital notification & ack
  5. Hospital arrival -> Patient handover -> AI Analytics & SUMO benchmark summary

Credentials are read strictly from environment variables (never hardcoded).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, Optional

import httpx


def _env(name: str, default: Optional[str] = None) -> str:
    val = os.getenv(name, default or "").strip()
    if not val:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return val


def _sign_hmac_v2(
    secret: str,
    device_id: str,
    seq: int,
    recorded_at: str,
    lat: float,
    lng: float,
    nonce: str,
) -> str:
    canonical = f"{device_id}|{seq}|{recorded_at}|{lat:.6f}|{lng:.6f}|{nonce}"
    return hmac.new(secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()


def _send_virtual_gps(
    client: httpx.Client,
    base_url: str,
    device_id: str,
    secret: str,
    seq: int,
    lat: float,
    lng: float,
    speed_kmh: float,
    heading: float,
) -> None:
    recorded_at = datetime.now(timezone.utc).isoformat()
    nonce = uuid.uuid4().hex[:16]
    sig = _sign_hmac_v2(secret, device_id, seq, recorded_at, lat, lng, nonce)
    resp = client.post(
        f"{base_url}/api/v1/telemetry/device",
        json={
            "device_id": device_id,
            "latitude": lat,
            "longitude": lng,
            "speed_kmh": speed_kmh,
            "heading": heading,
            "fix_valid": True,
            "accuracy_m": 4.5,
            "hdop": 0.9,
            "satellites": 11,
            "sequence_num": seq,
            "nonce": nonce,
            "is_simulated": True,
            "recorded_at": recorded_at,
            "hmac_signature": sig,
        },
        timeout=10.0,
    )
    resp.raise_for_status()


def _login(client: httpx.Client, base_url: str, staff_id: str, password: str, hospital_id: Optional[str] = None) -> Dict:
    body: Dict[str, str] = {"staff_id": staff_id, "password": password}
    if hospital_id:
        body["hospital_id"] = hospital_id
    r = client.post(f"{base_url}/api/v1/auth/login", json=body, timeout=15.0)
    r.raise_for_status()
    return r.json()


def main() -> int:
    base_url = os.getenv("DEMO_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    secrets_map = json.loads(_env("GPS_DEVICE_SECRETS"))
    dev1 = os.getenv("DEMO_DEVICE_1", "GPS-001")
    dev2 = os.getenv("DEMO_DEVICE_2", "GPS-002")
    if dev1 not in secrets_map or dev2 not in secrets_map:
        raise RuntimeError("GPS_DEVICE_SECRETS must include DEMO_DEVICE_1 and DEMO_DEVICE_2.")

    drv1_id = _env("DEMO_DRIVER1_ID")
    drv1_pw = _env("DEMO_DRIVER1_PASS")
    drv2_id = _env("DEMO_DRIVER2_ID")
    drv2_pw = _env("DEMO_DRIVER2_PASS")
    off_id = _env("DEMO_OFFICER_ID")
    off_pw = _env("DEMO_OFFICER_PASS")
    hosp_staff_id = _env("DEMO_HOSP_STAFF_ID")
    hosp_staff_pw = _env("DEMO_HOSP_STAFF_PASS")
    hosp_id = os.getenv("DEMO_HOSPITAL_ID", "HOSP-BLR-01")

    with httpx.Client() as client:
        print("[1/7] Authenticating Driver 1, Driver 2, Officer, and Hospital Staff...")
        s_d1 = _login(client, base_url, drv1_id, drv1_pw)
        s_d2 = _login(client, base_url, drv2_id, drv2_pw)
        s_off = _login(client, base_url, off_id, off_pw)
        s_hosp = _login(client, base_url, hosp_staff_id, hosp_staff_pw, hospital_id=hosp_id)

        h_d1 = {"Authorization": f"Bearer {s_d1['access_token']}"}
        h_d2 = {"Authorization": f"Bearer {s_d2['access_token']}"}
        h_off = {"Authorization": f"Bearer {s_off['access_token']}"}
        h_hosp = {"Authorization": f"Bearer {s_hosp['access_token']}"}

        seq1 = int(time.time())
        seq2 = int(time.time())
        print("[2/7] Sending Virtual GPS fixes & activating Stage 1 destination-free P3 mission...")
        _send_virtual_gps(client, base_url, dev1, secrets_map[dev1], seq1, 12.9645, 77.5872, 36.0, 0.0)
        seq1 += 1
        _send_virtual_gps(client, base_url, dev1, secrets_map[dev1], seq1, 12.9649, 77.5872, 36.0, 0.0)

        m1 = client.post(
            f"{base_url}/api/v1/missions/activate",
            headers=h_d1,
            json={"mission_type": "RESPOND", "emergency_priority": "P3", "origin_lat": 12.9649, "origin_lng": 77.5872},
            timeout=10.0,
        ).json()
        print(f"    Mission 1 activated: {m1['mission_code']} ({m1['emergency_priority']}, {m1['mission_stage']})")

        print("[3/7] Activating second ambulance (P2) & escalating Mission 1 P3 -> P1...")
        _send_virtual_gps(client, base_url, dev2, secrets_map[dev2], seq2, 12.9669, 77.5849, 36.0, 90.0)
        seq2 += 1
        _send_virtual_gps(client, base_url, dev2, secrets_map[dev2], seq2, 12.9669, 77.5852, 36.0, 90.0)
        m2 = client.post(
            f"{base_url}/api/v1/missions/activate",
            headers=h_d2,
            json={"mission_type": "RESPOND", "emergency_priority": "P2", "origin_lat": 12.9669, "origin_lng": 77.5852},
            timeout=10.0,
        ).json()
        client.patch(
            f"{base_url}/api/v1/missions/{m1['id']}/priority",
            headers=h_d1,
            json={"emergency_priority": "P1", "reason": "Demo escalation: critical patient status"},
            timeout=10.0,
        ).raise_for_status()
        adv = client.get(f"{base_url}/api/v1/officers/advisories", headers=h_off, timeout=10.0).json()
        print(f"    Officer active advisories: {len(adv.get('active_advisories', []))}")

        print("[4/7] Scene arrival -> Stage 2 hospital selection & transport...")
        client.post(f"{base_url}/api/v1/missions/{m1['id']}/emergency-arrived", headers=h_d1, timeout=10.0).raise_for_status()
        client.post(
            f"{base_url}/api/v1/missions/{m1['id']}/start-transport",
            headers=h_d1,
            json={"destination_hospital_id": hosp_id},
            timeout=15.0,
        ).raise_for_status()

        print("[5/7] Hospital incoming verification & acknowledgment...")
        inc = client.get(f"{base_url}/api/v1/hospital/incoming", headers=h_hosp, timeout=10.0).json()
        print(f"    Hospital {hosp_id} incoming count: {len(inc)}")
        client.post(f"{base_url}/api/v1/hospital/missions/{m1['id']}/acknowledge", headers=h_hosp, json={}, timeout=10.0).raise_for_status()

        print("[6/7] Hospital arrival & patient handover...")
        client.post(f"{base_url}/api/v1/missions/{m1['id']}/complete", headers=h_d1, timeout=10.0).raise_for_status()
        client.post(f"{base_url}/api/v1/hospital/missions/{m1['id']}/handover", headers=h_hosp, json={}, timeout=10.0).raise_for_status()
        client.post(f"{base_url}/api/v1/missions/{m2['id']}/cancel", headers=h_d2, json={"reason": "Demo cleanup"}, timeout=10.0).raise_for_status()

        print("[7/7] Fetching Officer AI Evaluation & SUMO Benchmark summary...")
        ai_eval = client.get(f"{base_url}/api/v1/officers/ai-evaluation", headers=h_off, timeout=10.0).json()
        bench = client.get(f"{base_url}/api/v1/officers/simulation-benchmark", headers=h_off, timeout=10.0).json()
        print(f"    AI model available={ai_eval.get('available')}, SUMO benchmark available={bench.get('available')}")
        print("Hackathon demonstration completed successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
