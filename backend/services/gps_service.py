"""GPS Telemetry Validation, Per-Source Buffers & Authoritative Source Manager."""

from __future__ import annotations

import math
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Deque, Dict, Optional, Tuple

from ..core.config import settings
from ..core.exceptions import AppError
from ..models.enums import GpsSource, GpsState
from ..models.schemas import (
    DeviceTelemetryIn,
    GpsSourceStatusOut,
    GpsTelemetryIn,
    GpsTelemetryOut,
)

MAX_ACCEPTABLE_ACCURACY_M = 100.0
MAX_ACCEPTABLE_HDOP = 4.5
MAX_PLAUSIBLE_SPEED_KMH = 180.0

# Separate per-(ambulance_id, source) buffers so incompatible sources never mix
_latest_by_source: Dict[Tuple[str, GpsSource], GpsTelemetryOut] = {}
_moving_speed_by_source: Dict[Tuple[str, GpsSource], Deque[float]] = {}
_telemetry_history: Dict[str, Deque[GpsTelemetryOut]] = {}

# Per-ambulance active source selection & hysteresis state
_active_source_by_amb: Dict[str, GpsSource] = {}
_dedicated_recovery_streak: Dict[str, int] = {}
_assigned_device_by_amb: Dict[str, str] = {}


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def register_ambulance_device(ambulance_id: str, device_id: Optional[str]) -> None:
    if ambulance_id and device_id:
        _assigned_device_by_amb[ambulance_id] = device_id


def _stale_threshold_for(source: GpsSource) -> float:
    if source == GpsSource.DEDICATED_VEHICLE_GPS:
        return settings.dedicated_gps_stale_sec
    return settings.smartphone_gps_stale_sec


def classify_gps_state(
    recorded_at: datetime,
    accuracy_m: Optional[float],
    now: datetime,
    source: GpsSource = GpsSource.SMARTPHONE_GPS,
    hdop: Optional[float] = None,
) -> GpsState:
    rec_utc = recorded_at if recorded_at.tzinfo else recorded_at.replace(tzinfo=timezone.utc)
    age_sec = (now - rec_utc).total_seconds()
    if age_sec > _stale_threshold_for(source):
        return GpsState.STALE
    if accuracy_m is not None and accuracy_m > MAX_ACCEPTABLE_ACCURACY_M:
        return GpsState.LOW_ACCURACY
    if hdop is not None and hdop > MAX_ACCEPTABLE_HDOP:
        return GpsState.LOW_ACCURACY
    return GpsState.AVAILABLE


def _is_source_fresh(ambulance_id: str, source: GpsSource, now: datetime) -> bool:
    pkt = _latest_by_source.get((ambulance_id, source))
    if not pkt:
        return False
    rec_utc = pkt.recorded_at if pkt.recorded_at.tzinfo else pkt.recorded_at.replace(tzinfo=timezone.utc)
    return (now - rec_utc).total_seconds() <= _stale_threshold_for(source)


def _select_authoritative_source(ambulance_id: str, now: datetime) -> Optional[GpsSource]:
    ded_fresh = _is_source_fresh(ambulance_id, GpsSource.DEDICATED_VEHICLE_GPS, now)
    phn_fresh = _is_source_fresh(ambulance_id, GpsSource.SMARTPHONE_GPS, now)
    current = _active_source_by_amb.get(ambulance_id)

    if current == GpsSource.DEDICATED_VEHICLE_GPS:
        if ded_fresh:
            return GpsSource.DEDICATED_VEHICLE_GPS
        if phn_fresh:
            _active_source_by_amb[ambulance_id] = GpsSource.SMARTPHONE_GPS
            _dedicated_recovery_streak[ambulance_id] = 0
            return GpsSource.SMARTPHONE_GPS
        return GpsSource.DEDICATED_VEHICLE_GPS

    if current == GpsSource.SMARTPHONE_GPS:
        if ded_fresh:
            streak = _dedicated_recovery_streak.get(ambulance_id, 0)
            if streak >= settings.dedicated_gps_recovery_fixes:
                _active_source_by_amb[ambulance_id] = GpsSource.DEDICATED_VEHICLE_GPS
                return GpsSource.DEDICATED_VEHICLE_GPS
            return GpsSource.SMARTPHONE_GPS
        if phn_fresh:
            return GpsSource.SMARTPHONE_GPS
        return GpsSource.SMARTPHONE_GPS

    # Initial selection
    if ded_fresh:
        _active_source_by_amb[ambulance_id] = GpsSource.DEDICATED_VEHICLE_GPS
        return GpsSource.DEDICATED_VEHICLE_GPS
    if phn_fresh:
        _active_source_by_amb[ambulance_id] = GpsSource.SMARTPHONE_GPS
        return GpsSource.SMARTPHONE_GPS
    return None


def process_gps_telemetry(ambulance_id: str, payload: GpsTelemetryIn) -> GpsTelemetryOut:
    """Process smartphone browser GPS telemetry."""
    now = datetime.now(timezone.utc)
    rec_utc = payload.recorded_at if payload.recorded_at.tzinfo else payload.recorded_at.replace(tzinfo=timezone.utc)

    if (rec_utc - now).total_seconds() > 60:
        raise AppError(422, "INVALID_GPS_TIMESTAMP", "GPS timestamp cannot be in the future.")

    src = payload.gps_source
    prev = _latest_by_source.get((ambulance_id, src))
    if prev is not None:
        prev_rec = prev.recorded_at if prev.recorded_at.tzinfo else prev.recorded_at.replace(tzinfo=timezone.utc)
        if rec_utc < prev_rec:
            raise AppError(422, "OUT_OF_ORDER_GPS", "Out-of-order GPS telemetry rejected.")

    gps_state = classify_gps_state(rec_utc, payload.accuracy_m, now, src)
    speed_kmh: Optional[float] = None
    speed_is_derived = False

    if payload.speed_mps is not None:
        speed_kmh = round(payload.speed_mps * 3.6, 1)
    elif prev is not None:
        prev_rec = prev.recorded_at if prev.recorded_at.tzinfo else prev.recorded_at.replace(tzinfo=timezone.utc)
        dt = (rec_utc - prev_rec).total_seconds()
        if 1.0 <= dt <= 30.0:
            dist_m = _haversine_meters(prev.latitude, prev.longitude, payload.latitude, payload.longitude)
            derived = (dist_m / dt) * 3.6
            if derived <= MAX_PLAUSIBLE_SPEED_KMH:
                speed_kmh = round(derived, 1)
                speed_is_derived = True

    if speed_kmh is not None and speed_kmh > MAX_PLAUSIBLE_SPEED_KMH:
        raise AppError(422, "IMPLAUSIBLE_GPS_SPEED", "Implausible GPS velocity rejected.")

    speed_display = (
        "Speed unavailable"
        if speed_kmh is None
        else f"{round(speed_kmh)} km/h (est. GPS-derived)"
        if speed_is_derived
        else f"{round(speed_kmh)} km/h"
    )

    if speed_kmh is not None and speed_kmh > 3.0 and gps_state == GpsState.AVAILABLE:
        buf = _moving_speed_by_source.setdefault((ambulance_id, src), deque(maxlen=6))
        buf.append(speed_kmh)

    out = GpsTelemetryOut(
        ambulance_id=ambulance_id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        speed_kmh=speed_kmh,
        speed_display=speed_display,
        speed_is_derived=speed_is_derived,
        heading=payload.heading,
        accuracy_m=payload.accuracy_m,
        gps_source=src,
        gps_state=gps_state,
        recorded_at=rec_utc,
        received_at=now,
    )
    _latest_by_source[(ambulance_id, src)] = out
    _select_authoritative_source(ambulance_id, now)
    _append_history(ambulance_id, out, now)
    return out


def process_device_telemetry(ambulance_id: str, payload: DeviceTelemetryIn) -> Tuple[GpsTelemetryOut, bool]:
    """
    Process dedicated vehicle GPS tracker telemetry.
    Returns (GpsTelemetryOut, is_active_authoritative_source).
    """
    if not payload.fix_valid:
        raise AppError(422, "INVALID_GPS_FIX", "GNSS fix is not valid.")

    now = datetime.now(timezone.utc)
    rec_utc = payload.recorded_at if payload.recorded_at.tzinfo else payload.recorded_at.replace(tzinfo=timezone.utc)

    if (rec_utc - now).total_seconds() > 60:
        raise AppError(422, "INVALID_GPS_TIMESTAMP", "GPS timestamp cannot be in the future.")

    src = GpsSource.DEDICATED_VEHICLE_GPS
    prev = _latest_by_source.get((ambulance_id, src))
    if prev is not None:
        prev_rec = prev.recorded_at if prev.recorded_at.tzinfo else prev.recorded_at.replace(tzinfo=timezone.utc)
        if rec_utc < prev_rec:
            raise AppError(422, "OUT_OF_ORDER_GPS", "Out-of-order GPS telemetry rejected.")
        dt = (rec_utc - prev_rec).total_seconds()
        if dt > 0:
            dist_m = _haversine_meters(prev.latitude, prev.longitude, payload.latitude, payload.longitude)
            implied_kmh = (dist_m / dt) * 3.6
            if implied_kmh > MAX_PLAUSIBLE_SPEED_KMH:
                raise AppError(422, "IMPLAUSIBLE_TELEMETRY", "Implausible location jump rejected.")

    gps_state = classify_gps_state(rec_utc, payload.accuracy_m, now, src, payload.hdop)
    if gps_state == GpsState.STALE:
        raise AppError(422, "STALE_TELEMETRY", "Telemetry timestamp is too old.")

    speed_kmh = round(payload.speed_kmh, 1) if payload.speed_kmh is not None else None
    speed_display = f"{round(speed_kmh)} km/h" if speed_kmh is not None else "Speed unavailable"

    if speed_kmh is not None and speed_kmh > 3.0 and gps_state == GpsState.AVAILABLE:
        buf = _moving_speed_by_source.setdefault((ambulance_id, src), deque(maxlen=6))
        buf.append(speed_kmh)

    _assigned_device_by_amb[ambulance_id] = payload.device_id
    out = GpsTelemetryOut(
        ambulance_id=ambulance_id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        speed_kmh=speed_kmh,
        speed_display=speed_display,
        speed_is_derived=False,
        heading=payload.heading,
        accuracy_m=payload.accuracy_m,
        hdop=payload.hdop,
        device_id=payload.device_id,
        is_simulated=payload.is_simulated,
        gps_source=src,
        gps_state=gps_state,
        recorded_at=rec_utc,
        received_at=now,
    )
    _latest_by_source[(ambulance_id, src)] = out
    _dedicated_recovery_streak[ambulance_id] = _dedicated_recovery_streak.get(ambulance_id, 0) + 1
    selected = _select_authoritative_source(ambulance_id, now)
    _append_history(ambulance_id, out, now)
    return out, (selected == GpsSource.DEDICATED_VEHICLE_GPS)


def _append_history(ambulance_id: str, out: GpsTelemetryOut, now: datetime) -> None:
    hist = _telemetry_history.setdefault(ambulance_id, deque(maxlen=200))
    hist.append(out)
    cutoff = now - timedelta(hours=settings.telemetry_retention_hours)
    while hist and hist[0].received_at < cutoff:
        hist.popleft()


def get_latest_gps(ambulance_id: str) -> Optional[GpsTelemetryOut]:
    now = datetime.now(timezone.utc)
    selected = _select_authoritative_source(ambulance_id, now)
    if selected is None:
        # Preserve last known position with STALE state if any historical fix exists
        ded = _latest_by_source.get((ambulance_id, GpsSource.DEDICATED_VEHICLE_GPS))
        phn = _latest_by_source.get((ambulance_id, GpsSource.SMARTPHONE_GPS))
        candidate = ded or phn
        if candidate is None:
            return None
        return candidate.model_copy(update={"gps_state": GpsState.STALE})

    latest = _latest_by_source.get((ambulance_id, selected))
    if not latest:
        return None
    rec_utc = latest.recorded_at if latest.recorded_at.tzinfo else latest.recorded_at.replace(tzinfo=timezone.utc)
    cur_state = classify_gps_state(rec_utc, latest.accuracy_m, now, selected, latest.hdop)
    if cur_state != latest.gps_state:
        latest = latest.model_copy(update={"gps_state": cur_state})
        _latest_by_source[(ambulance_id, selected)] = latest
    return latest


def get_gps_source_status(ambulance_id: str) -> GpsSourceStatusOut:
    now = datetime.now(timezone.utc)
    ded = _latest_by_source.get((ambulance_id, GpsSource.DEDICATED_VEHICLE_GPS))
    phn = _latest_by_source.get((ambulance_id, GpsSource.SMARTPHONE_GPS))
    latest = get_latest_gps(ambulance_id)
    ded_fresh = _is_source_fresh(ambulance_id, GpsSource.DEDICATED_VEHICLE_GPS, now)

    if latest is None:
        label = "GPS unavailable"
        state = GpsState.UNAVAILABLE
        src = None
    else:
        src = latest.gps_source
        state = latest.gps_state
        if state == GpsState.STALE:
            label = "GPS stale"
        elif state == GpsState.LOW_ACCURACY:
            label = "Low GPS accuracy"
        elif src == GpsSource.DEDICATED_VEHICLE_GPS:
            label = "Vehicle GPS (Simulated)" if latest.is_simulated else "Vehicle GPS"
        else:
            label = "Phone GPS"

    quality = None
    if latest:
        parts = []
        if latest.hdop is not None:
            parts.append(f"HDOP {latest.hdop:.1f}")
        if latest.accuracy_m is not None:
            parts.append(f"±{round(latest.accuracy_m)} m")
        quality = " • ".join(parts) if parts else None

    return GpsSourceStatusOut(
        ambulance_id=ambulance_id,
        assigned_device_id=_assigned_device_by_amb.get(ambulance_id),
        device_connected=ded_fresh,
        is_simulated=bool(latest and latest.is_simulated),
        active_gps_source=src,
        gps_state=state,
        status_label=label,
        last_device_communication_at=ded.received_at if ded else None,
        last_phone_communication_at=phn.received_at if phn else None,
        signal_quality=quality,
        latest_location=latest,
    )


def get_smoothed_moving_speed(ambulance_id: str) -> Optional[float]:
    now = datetime.now(timezone.utc)
    selected = _select_authoritative_source(ambulance_id, now)
    if selected is None:
        return None
    buf = _moving_speed_by_source.get((ambulance_id, selected))
    if not buf:
        return None
    return round(sum(buf) / len(buf), 1)


def reset_gps_state_for_tests() -> None:
    _latest_by_source.clear()
    _moving_speed_by_source.clear()
    _telemetry_history.clear()
    _active_source_by_amb.clear()
    _dedicated_recovery_streak.clear()
    _assigned_device_by_amb.clear()
