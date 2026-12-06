"""Centralized Async OSRM Road-Following Routing, Turn Steps & Progress Engine."""

from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
import httpx

from ..core.config import settings
from ..core.exceptions import AppError
from ..models.schemas import RouteStepOut
from .supabase_service import get_http_client

logger = logging.getLogger("green_corridor.routing")

FALLBACK_OSRM_BASE_URL = "https://routing.openstreetmap.de/routed-car/route/v1/driving"
ROUTING_HEADERS = {"User-Agent": "GreenCorridor-Healthcare-Bengaluru/2.0"}


@dataclass
class RoadRouteResult:
    coordinates: List[List[float]]  # [[lat, lng], ...]
    distance_meters: float
    duration_seconds: float
    steps: List[RouteStepOut] = field(default_factory=list)


_CACHE_TTL_SEC = 30.0
_route_cache: Dict[str, Tuple[float, RoadRouteResult]] = {}


def _haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _normalize_maneuver(step: Dict[str, Any]) -> RouteStepOut:
    maneuver = step.get("maneuver") or {}
    m_type = str(maneuver.get("type") or "continue").lower()
    modifier = maneuver.get("modifier")
    mod_str = str(modifier).lower() if modifier else None
    exit_num = maneuver.get("exit")
    road_name = str(step.get("name") or "").strip()
    loc = maneuver.get("location")

    if m_type == "arrive":
        instr = "Arrive at destination"
    elif m_type in ("roundabout", "rotary"):
        instr = f"Take exit {exit_num} at roundabout" if exit_num else "Enter the roundabout"
    elif m_type == "exit roundabout":
        instr = "Exit the roundabout"
    elif m_type in ("off ramp", "exit"):
        instr = "Take the exit"
    elif mod_str == "uturn":
        instr = "Make a U-turn"
    elif mod_str == "slight left":
        instr = "Slight left"
    elif mod_str == "slight right":
        instr = "Slight right"
    elif mod_str in ("left", "sharp left"):
        instr = "Turn left"
    elif mod_str in ("right", "sharp right"):
        instr = "Turn right"
    else:
        instr = "Continue straight"

    return RouteStepOut(
        instruction=instr,
        maneuver_type=m_type,
        modifier=mod_str,
        road_name=road_name,
        distance_m=round(float(step.get("distance") or 0.0), 1),
        duration_sec=round(float(step.get("duration") or 0.0), 1),
        lat=float(loc[1]) if loc and len(loc) >= 2 else None,
        lng=float(loc[0]) if loc and len(loc) >= 2 else None,
    )


def compute_route_progress(
    lat: float,
    lng: float,
    coordinates: List[List[float]],
    last_idx: int = 0,
    deviation_threshold_m: float = 55.0,
) -> Dict[str, Any]:
    """
    Monotonic route-progress matcher: searches forward window first to prevent
    jumping across parallel/overlapping roads.
    """
    if not coordinates or len(coordinates) < 2:
        return {"progress_idx": 0, "cross_track_m": 0.0, "remaining_distance_m": 0.0, "deviated": False}

    n = len(coordinates)
    start_i = max(0, min(last_idx, n - 1))
    end_i = min(n, start_i + 45)

    best_idx = start_i
    best_dist = float("inf")
    for i in range(start_i, end_i):
        d = _haversine_m(lat, lng, coordinates[i][0], coordinates[i][1])
        if d < best_dist:
            best_dist = d
            best_idx = i

    # If far off forward window, check full polyline before declaring deviation
    if best_dist > deviation_threshold_m:
        for i in range(0, n):
            d = _haversine_m(lat, lng, coordinates[i][0], coordinates[i][1])
            if d < best_dist:
                best_dist = d
                best_idx = i

    rem_m = 0.0
    for i in range(best_idx, n - 1):
        rem_m += _haversine_m(coordinates[i][0], coordinates[i][1], coordinates[i + 1][0], coordinates[i + 1][1])

    return {
        "progress_idx": best_idx,
        "cross_track_m": round(best_dist, 1),
        "remaining_distance_m": round(rem_m, 1),
        "deviated": best_dist > deviation_threshold_m,
    }


def _parse_geojson_coordinates(raw_coords: Any) -> List[List[float]]:
    """
    Validate every GeoJSON [lng, lat] or [lng, lat, alt] coordinate independently
    and convert to internal [lat, lng] format without straight-line fallback.
    """
    if not isinstance(raw_coords, list) or len(raw_coords) < 2:
        raise AppError(502, "INVALID_ROUTE_GEOMETRY", "Road routing returned invalid geometry.")

    parsed: List[List[float]] = []
    for item in raw_coords:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            raise AppError(502, "INVALID_ROUTE_GEOMETRY", "Road routing returned malformed coordinate.")
        try:
            lng = float(item[0])
            lat = float(item[1])
        except (TypeError, ValueError) as exc:
            raise AppError(502, "INVALID_ROUTE_GEOMETRY", "Road routing returned non-numeric coordinate.") from exc
        if not (math.isfinite(lat) and math.isfinite(lng)):
            raise AppError(502, "INVALID_ROUTE_GEOMETRY", "Road routing returned non-finite coordinate.")
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
            raise AppError(502, "INVALID_ROUTE_GEOMETRY", "Road routing returned out-of-range coordinate.")
        parsed.append([round(lat, 6), round(lng, 6)])

    if len(parsed) < 2:
        raise AppError(502, "INVALID_ROUTE_GEOMETRY", "Road routing returned insufficient coordinates.")
    return parsed


async def fetch_osrm_road_route(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
) -> RoadRouteResult:
    """
    Fetch road-following geometry + normalized turn steps from OSRM.
    Never falls back to straight-line geometry.
    """
    if not settings.osrm_base_url:
        raise AppError(502, "ROUTING_UNAVAILABLE", "Road routing service is not configured.")

    cache_key = f"{origin_lat:.4f},{origin_lng:.4f}->{dest_lat:.4f},{dest_lng:.4f}"
    now = time.monotonic()
    cached = _route_cache.get(cache_key)
    if cached and (now - cached[0]) < _CACHE_TTL_SEC:
        return cached[1]

    candidates = [settings.osrm_base_url]
    if FALLBACK_OSRM_BASE_URL not in candidates:
        candidates.append(FALLBACK_OSRM_BASE_URL)

    client = get_http_client()
    resp = None
    last_err = None

    for base_url in candidates:
        url = (
            f"{base_url}/{origin_lng:.6f},{origin_lat:.6f};{dest_lng:.6f},{dest_lat:.6f}"
            "?overview=full&geometries=geojson&steps=true"
        )
        try:
            r = await client.get(url, headers=ROUTING_HEADERS)
            if r.status_code == 200:
                resp = r
                break
            last_err = f"HTTP {r.status_code}"
        except httpx.TimeoutException:
            last_err = "timeout"
        except httpx.RequestError as exc:
            last_err = type(exc).__name__

    if resp is None:
        logger.warning("osrm_routing_failed reason=%s", last_err)
        raise AppError(502, "ROUTING_UNREACHABLE", "Road routing service is unavailable.")

    payload = resp.json()
    if payload.get("code") != "Ok" or not payload.get("routes"):
        raise AppError(502, "ROUTE_NOT_FOUND", "No road route found between the selected points.")

    route = payload["routes"][0]
    raw_coords = (route.get("geometry") or {}).get("coordinates") or []
    coordinates = _parse_geojson_coordinates(raw_coords)
    steps_out: List[RouteStepOut] = []
    for leg in route.get("legs") or []:
        for st in leg.get("steps") or []:
            steps_out.append(_normalize_maneuver(st))

    result = RoadRouteResult(
        coordinates=coordinates,
        distance_meters=round(float(route.get("distance") or 0.0), 1),
        duration_seconds=round(float(route.get("duration") or 0.0), 1),
        steps=steps_out,
    )
    if len(_route_cache) > 200:
        _route_cache.clear()
    _route_cache[cache_key] = (now, result)
    return result
