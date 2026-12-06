"""
Phase C — Virtual GPS Tracker Utility (OSRM Road-Following)
Green Corridor (Healthcare) — Bengaluru

Simulates 1..4 dedicated vehicle GPS devices (`GPS-001` .. `GPS-004`) moving along
real Bengaluru roads using OSRM route geometry and sending HMAC-SHA256 v2 signed
telemetry with `is_simulated=True` to `POST /api/v1/devices/telemetry`.

Note:
- Preserves all hardware ESP32 integration (`hardware/esp32_emergency_gps_tracker.ino`).
- Never uses straight-line interpolation between origin and destination; always
  follows OSRM road polyline segments and computes real road-segment bearings.
- Supports simulated disconnect/fallback/recovery (`--disconnect-after`, `--resume-after`).

Usage examples:
  python scripts/dev_gps_device_client.py --devices GPS-001
  python scripts/dev_gps_device_client.py --devices all --speed-kmh 48 --interval-sec 2
  python scripts/dev_gps_device_client.py --devices GPS-001 --disconnect-after 6 --resume-after 10
"""

from __future__ import annotations

import argparse
import asyncio
import math
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.core.config import settings
from backend.models.schemas import DeviceTelemetryIn
from backend.services.device_service import GpsDeviceRegistry
from backend.services.hospital_directory import VERIFIED_BENGALURU_HOSPITALS, get_hospital
from backend.services.routing_service import fetch_osrm_road_route

DEFAULT_ORIGINS: Dict[str, Tuple[float, float]] = {
    "GPS-001": (12.9345, 77.6101),  # Koramangala / Dairy Circle corridor
    "GPS-002": (12.9716, 77.5946),  # MG Road / Cubbon Park
    "GPS-003": (12.9141, 77.6412),  # HSR Layout / Silk Board
    "GPS-004": (13.0068, 77.5696),  # Malleswaram / Yeshwanthpur
}

VIRTUAL_FIRMWARE_VERSION = "virtual-gps-3.2"


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in meters between two WGS84 points."""
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def compute_bearing_deg(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Initial forward bearing in degrees [0, 360) from point 1 to point 2."""
    if abs(lat1 - lat2) < 1e-9 and abs(lng1 - lng2) < 1e-9:
        return 0.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    x = math.sin(dl) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dl)
    bearing = math.degrees(math.atan2(x, y))
    return (bearing + 360.0) % 360.0


def polyline_length_meters(coords: List[List[float]]) -> float:
    total = 0.0
    for idx in range(len(coords) - 1):
        total += haversine_meters(coords[idx][0], coords[idx][1], coords[idx + 1][0], coords[idx + 1][1])
    return total


def interpolate_along_polyline(
    coords: List[List[float]], distance_m: float
) -> Tuple[float, float, float, bool]:
    """
    Returns (lat, lng, heading_deg, reached_end) at `distance_m` along an OSRM
    `[[lat, lng], ...]` polyline.
    """
    if not coords:
        raise ValueError("Route polyline cannot be empty")
    if len(coords) == 1:
        return float(coords[0][0]), float(coords[0][1]), 0.0, True

    if distance_m <= 0.0:
        heading = compute_bearing_deg(coords[0][0], coords[0][1], coords[1][0], coords[1][1])
        return float(coords[0][0]), float(coords[0][1]), round(heading, 1), False

    remaining = distance_m
    for idx in range(len(coords) - 1):
        lat1, lng1 = float(coords[idx][0]), float(coords[idx][1])
        lat2, lng2 = float(coords[idx + 1][0]), float(coords[idx + 1][1])
        seg_len = haversine_meters(lat1, lng1, lat2, lng2)
        if seg_len <= 1e-6:
            continue
        if remaining <= seg_len:
            frac = remaining / seg_len
            lat = lat1 + (lat2 - lat1) * frac
            lng = lng1 + (lng2 - lng1) * frac
            heading = compute_bearing_deg(lat1, lng1, lat2, lng2)
            return round(lat, 6), round(lng, 6), round(heading, 1), False
        remaining -= seg_len

    last_lat, last_lng = float(coords[-1][0]), float(coords[-1][1])
    prev_lat, prev_lng = float(coords[-2][0]), float(coords[-2][1])
    heading = compute_bearing_deg(prev_lat, prev_lng, last_lat, last_lng)
    return round(last_lat, 6), round(last_lng, 6), round(heading, 1), True


def build_signed_telemetry_request(
    *,
    device_id: str,
    secret: str,
    latitude: float,
    longitude: float,
    speed_kmh: float,
    heading: float,
    sequence_number: int,
    recorded_at: Optional[datetime] = None,
    is_simulated: bool = True,
) -> Tuple[Dict[str, str], dict]:
    """Builds HMAC-SHA256 v2 headers and JSON payload for /api/v1/devices/telemetry."""
    ts = recorded_at or datetime.now(timezone.utc)
    payload = DeviceTelemetryIn(
        device_id=device_id,
        latitude=latitude,
        longitude=longitude,
        speed_kmh=round(max(0.0, min(speed_kmh, 175.0)), 1),
        heading=round(heading % 360.0, 1),
        fix_valid=True,
        hdop=1.1,
        recorded_at=ts,
        sequence_number=sequence_number,
        firmware_version=VIRTUAL_FIRMWARE_VERSION,
        is_simulated=is_simulated,
    )
    signature = GpsDeviceRegistry.compute_hmac_v2(payload, secret)
    headers = {
        "X-Device-Id": device_id,
        "X-Signature": signature,
        "X-Signature-Format": "v2",
    }
    body = payload.model_dump(mode="json")
    return headers, body


@dataclass
class VirtualDeviceRunner:
    device_id: str
    secret: str
    route_coords: List[List[float]]
    total_distance_m: float
    speed_kmh: float
    hospital_name: str
    distance_traveled_m: float = 0.0
    sequence_number: int = 1
    finished: bool = False


async def _prepare_runners(
    device_ids: List[str],
    hospital_arg: str,
    speed_kmh: float,
    secret_override: Optional[str],
) -> List[VirtualDeviceRunner]:
    hospitals = VERIFIED_BENGALURU_HOSPITALS
    runners: List[VirtualDeviceRunner] = []

    for idx, dev_id in enumerate(device_ids):
        secret = secret_override or settings.gps_device_secrets.get(dev_id)
        if not secret:
            raise RuntimeError(
                f"No HMAC secret configured for {dev_id}. "
                f"Set GPS_DEVICE_SECRETS in .env or pass --secret."
            )

        origin_lat, origin_lng = DEFAULT_ORIGINS.get(dev_id, (12.9716, 77.5946))
        if hospital_arg == "auto":
            hosp = hospitals[idx % len(hospitals)]
        else:
            hosp = get_hospital(hospital_arg)
            if hosp is None:
                raise RuntimeError(f"Unknown hospital id: {hospital_arg}")

        route = await fetch_osrm_road_route(
            origin_lat, origin_lng, hosp.latitude, hosp.longitude
        )
        total_m = polyline_length_meters(route.coordinates)
        print(
            f"[virtual-gps] {dev_id}: route ready -> {hosp.hospital_name} "
            f"({len(route.coordinates)} OSRM points, {total_m / 1000.0:.2f} km, "
            f"source={route.route_source})"
        )
        runners.append(
            VirtualDeviceRunner(
                device_id=dev_id,
                secret=secret,
                route_coords=route.coordinates,
                total_distance_m=total_m,
                speed_kmh=speed_kmh,
                hospital_name=hosp.hospital_name,
            )
        )
    return runners


def _parse_devices(raw: str) -> List[str]:
    if raw.strip().lower() == "all":
        return ["GPS-001", "GPS-002", "GPS-003", "GPS-004"]
    return [d.strip().upper() for d in raw.split(",") if d.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Green Corridor Phase C — OSRM Road-Following Virtual GPS Tracker"
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Backend base URL")
    parser.add_argument(
        "--devices",
        default="GPS-001",
        help="Comma-separated device IDs (e.g. GPS-001,GPS-002) or 'all'",
    )
    parser.add_argument(
        "--hospital",
        default="auto",
        help="Target hospital ID from directory, or 'auto' for distinct hospitals per device",
    )
    parser.add_argument("--speed-kmh", type=float, default=45.0, help="Simulated speed in km/h")
    parser.add_argument("--interval-sec", type=float, default=2.0, help="Telemetry interval (seconds)")
    parser.add_argument("--steps", type=int, default=0, help="Max ticks (0 = until arrival)")
    parser.add_argument("--loop", action="store_true", help="Loop back to start on arrival")
    parser.add_argument("--once", action="store_true", help="Send one fix per device and exit")
    parser.add_argument(
        "--disconnect-after",
        type=int,
        default=0,
        help="Pause first device after N ticks to simulate GPS disconnect",
    )
    parser.add_argument(
        "--resume-after",
        type=int,
        default=0,
        help="Resume first device at tick N to test 2-fix recovery",
    )
    parser.add_argument("--secret", default=None, help="Optional HMAC secret override")
    args = parser.parse_args()

    device_ids = _parse_devices(args.devices)
    if not device_ids:
        print("[virtual-gps] No devices specified.", file=sys.stderr)
        return 1

    runners = asyncio.run(
        _prepare_runners(device_ids, args.hospital, args.speed_kmh, args.secret)
    )
    endpoint = f"{args.base_url.rstrip('/')}/api/v1/devices/telemetry"
    step_meters = (args.speed_kmh * 1000.0 / 3600.0) * max(args.interval_sec, 0.25)

    tick = 0
    try:
        with httpx.Client(timeout=10.0) as client:
            while True:
                tick += 1
                all_done = True
                for idx, r in enumerate(runners):
                    if r.finished and not args.loop:
                        continue
                    all_done = False

                    # Optional disconnect/resume simulation on primary selected device
                    if (
                        idx == 0
                        and args.disconnect_after > 0
                        and tick >= args.disconnect_after
                        and (args.resume_after <= 0 or tick < args.resume_after)
                    ):
                        print(
                            f"[tick {tick}] {r.device_id}: SIMULATED DISCONNECT "
                            f"(waiting for resume={args.resume_after or 'never'})"
                        )
                        continue

                    lat, lng, heading, reached = interpolate_along_polyline(
                        r.route_coords, r.distance_traveled_m
                    )
                    headers, body = build_signed_telemetry_request(
                        device_id=r.device_id,
                        secret=r.secret,
                        latitude=lat,
                        longitude=lng,
                        speed_kmh=0.0 if reached else r.speed_kmh,
                        heading=heading,
                        sequence_number=r.sequence_number,
                        is_simulated=True,
                    )
                    resp = client.post(endpoint, headers=headers, json=body)
                    status = resp.status_code
                    detail = ""
                    if status == 200:
                        data = resp.json()
                        detail = (
                            f"amb={data.get('ambulance_code')} "
                            f"src={data.get('gps_source')} "
                            f"sim={data.get('is_simulated')}"
                        )
                    else:
                        detail = resp.text[:160]
                    print(
                        f"[tick {tick}] {r.device_id} seq={r.sequence_number} "
                        f"({lat:.5f},{lng:.5f}) hdg={heading:.0f}° -> HTTP {status} {detail}"
                    )

                    r.sequence_number += 1
                    if reached:
                        if args.loop:
                            r.distance_traveled_m = 0.0
                        else:
                            r.finished = True
                    else:
                        r.distance_traveled_m += step_meters

                if args.once or (args.steps > 0 and tick >= args.steps) or all_done:
                    break
                time.sleep(max(args.interval_sec, 0.25))
    except KeyboardInterrupt:
        print("\n[virtual-gps] Stopped by user.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
