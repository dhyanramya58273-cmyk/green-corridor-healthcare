"""Authoritative ETA & Speed Display Calculator — Green Corridor (Healthcare)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..core.config import settings
from ..models.enums import GpsState


@dataclass(frozen=True)
class EtaCalculation:
    eta_minutes: int
    eta_label: str
    effective_speed_kmh: float
    actual_speed_kmh: Optional[float]
    actual_speed_display: str


def calculate_eta(
    distance_meters: float,
    actual_speed_kmh: Optional[float],
    gps_state: GpsState,
    smoothed_moving_speed_kmh: Optional[float] = None,
) -> EtaCalculation:
    """
    Consistent ETA rules for both Driver and Officer applications:
    1. Moving ambulance: uses smoothed recent reliable GPS speed.
    2. Temporary stop: retains recent reliable moving-speed history.
    3. Stationary without moving history: uses configured 35 km/h planning speed,
       while keeping actual displayed speed at 0 km/h.
    4. GPS unavailable: uses configured 35 km/h planning speed if valid road
       distance exists, clearly labelled as planning estimate.
    Never claims live traffic congestion.
    """
    distance_km = max(0.0, distance_meters / 1000.0)
    planning_speed = settings.eta_planning_speed_kmh

    if gps_state == GpsState.UNAVAILABLE or actual_speed_kmh is None:
        actual_display = "Speed unavailable" if gps_state == GpsState.UNAVAILABLE or actual_speed_kmh is None else f"{round(actual_speed_kmh)} km/h"
        if smoothed_moving_speed_kmh and smoothed_moving_speed_kmh > 5.0:
            eff = smoothed_moving_speed_kmh
            mins = max(1, round((distance_km / eff) * 60.0))
            return EtaCalculation(
                eta_minutes=mins,
                eta_label=f"Recent moving speed ({round(eff)} km/h, no live traffic)",
                effective_speed_kmh=eff,
                actual_speed_kmh=actual_speed_kmh,
                actual_speed_display=actual_display,
            )
        mins = max(1, round((distance_km / planning_speed) * 60.0))
        return EtaCalculation(
            eta_minutes=mins,
            eta_label=f"Planning estimate ({round(planning_speed)} km/h, no live traffic)",
            effective_speed_kmh=planning_speed,
            actual_speed_kmh=actual_speed_kmh,
            actual_speed_display=actual_display,
        )

    rounded_actual = max(0, round(actual_speed_kmh))
    actual_display = f"{rounded_actual} km/h"

    if actual_speed_kmh > 3.0:
        eff = smoothed_moving_speed_kmh if (smoothed_moving_speed_kmh and smoothed_moving_speed_kmh > 3.0) else actual_speed_kmh
        mins = max(1, round((distance_km / eff) * 60.0))
        return EtaCalculation(
            eta_minutes=mins,
            eta_label=f"Based on GPS speed ({round(eff)} km/h, no live traffic)",
            effective_speed_kmh=eff,
            actual_speed_kmh=actual_speed_kmh,
            actual_speed_display=actual_display,
        )

    # Stationary (0 km/h)
    if smoothed_moving_speed_kmh and smoothed_moving_speed_kmh > 5.0:
        eff = smoothed_moving_speed_kmh
        mins = max(1, round((distance_km / eff) * 60.0))
        return EtaCalculation(
            eta_minutes=mins,
            eta_label=f"Temporary stop (recent {round(eff)} km/h, no live traffic)",
            effective_speed_kmh=eff,
            actual_speed_kmh=0.0,
            actual_speed_display="0 km/h",
        )

    mins = max(1, round((distance_km / planning_speed) * 60.0))
    return EtaCalculation(
        eta_minutes=mins,
        eta_label=f"Stationary planning estimate ({round(planning_speed)} km/h, no live traffic)",
        effective_speed_kmh=planning_speed,
        actual_speed_kmh=0.0,
        actual_speed_display="0 km/h",
    )
