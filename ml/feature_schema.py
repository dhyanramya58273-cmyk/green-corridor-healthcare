"""
Phase E — Queue Clearance Feature Schema & Input Validation
Green Corridor (Healthcare) — Bengaluru

Single source of truth for:
- Prediction target definition (`queue_clearance_sec`):
  Measured time (seconds) required for a defined stopped queue at a signalized
  approach to clear the stop line after green onset.
- Prediction-time features (all genuinely observable from Phase D camera vision
  and junction configuration, with explicit NaN support for optional fields).
- Input validation & out-of-distribution (OOD) checks before inference.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

MODEL_VERSION = "lgbm-queue-blr-v1.0.0"

FEATURE_COLUMNS: List[str] = [
    "stopped_vehicle_count",
    "total_vehicle_count",
    "car_count",
    "motorcycle_count",
    "bus_count",
    "truck_count",
    "heavy_vehicle_ratio",
    "two_wheeler_ratio",
    "usable_lanes",
    "queue_density_per_lane",
    "downstream_occupancy_pct",
    "prev_cycle_discharge_vps",
]

TARGET_COLUMN = "queue_clearance_sec"
GROUP_COLUMN = "simulation_run_id"

# Validated operational bounds (aligned with SUMO training domain)
FEATURE_BOUNDS: Dict[str, Tuple[float, float]] = {
    "stopped_vehicle_count": (0.0, 120.0),
    "total_vehicle_count": (0.0, 160.0),
    "car_count": (0.0, 120.0),
    "motorcycle_count": (0.0, 120.0),
    "bus_count": (0.0, 40.0),
    "truck_count": (0.0, 40.0),
    "heavy_vehicle_ratio": (0.0, 1.0),
    "two_wheeler_ratio": (0.0, 1.0),
    "usable_lanes": (1.0, 4.0),
    "queue_density_per_lane": (0.0, 80.0),
    "downstream_occupancy_pct": (0.0, 100.0),
    "prev_cycle_discharge_vps": (0.0, 4.0),
}


@dataclass
class ValidatedFeatureResult:
    valid: bool
    features: Optional[Dict[str, float]]
    reason: Optional[str] = None
    warnings: List[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.warnings is None:
            self.warnings = []


def build_and_validate_features(raw: Dict[str, Any]) -> ValidatedFeatureResult:
    """
    Validates prediction-time inputs without fabricating missing optional values
    such as `downstream_occupancy_pct` or `prev_cycle_discharge_vps`.
    """
    warnings: List[str] = []

    if raw.get("stopped_vehicle_count") is None:
        return ValidatedFeatureResult(False, None, "Missing stopped_vehicle_count")
    if raw.get("usable_lanes") is None:
        return ValidatedFeatureResult(False, None, "Missing usable_lanes configuration")

    try:
        stopped = float(raw["stopped_vehicle_count"])
        total = float(raw.get("total_vehicle_count", stopped))
        cars = float(raw.get("car_count", 0.0))
        motos = float(raw.get("motorcycle_count", 0.0))
        buses = float(raw.get("bus_count", 0.0))
        trucks = float(raw.get("truck_count", 0.0))
        lanes = float(raw["usable_lanes"])
    except (TypeError, ValueError) as exc:
        return ValidatedFeatureResult(False, None, f"Invalid numeric feature: {exc}")

    if stopped < 0 or total < 0 or lanes < 1:
        return ValidatedFeatureResult(False, None, "Negative counts or invalid lane count")
    if total < stopped:
        total = stopped
        warnings.append("Adjusted total_vehicle_count to match stopped_vehicle_count")

    denom = max(1.0, stopped)
    heavy_ratio = min(1.0, max(0.0, (buses + trucks) / denom))
    moto_ratio = min(1.0, max(0.0, motos / denom))
    density = stopped / lanes

    ds_raw = raw.get("downstream_occupancy_pct")
    if ds_raw is None or (isinstance(ds_raw, float) and ds_raw != ds_raw):
        downstream_occ = float("nan")
        warnings.append("downstream_occupancy_pct unavailable (using NaN)")
    else:
        downstream_occ = float(ds_raw)

    disch_raw = raw.get("prev_cycle_discharge_vps")
    if disch_raw is None or (isinstance(disch_raw, float) and disch_raw != disch_raw):
        prev_discharge = float("nan")
    else:
        prev_discharge = float(disch_raw)

    features: Dict[str, float] = {
        "stopped_vehicle_count": stopped,
        "total_vehicle_count": total,
        "car_count": cars,
        "motorcycle_count": motos,
        "bus_count": buses,
        "truck_count": trucks,
        "heavy_vehicle_ratio": round(heavy_ratio, 4),
        "two_wheeler_ratio": round(moto_ratio, 4),
        "usable_lanes": lanes,
        "queue_density_per_lane": round(density, 4),
        "downstream_occupancy_pct": downstream_occ,
        "prev_cycle_discharge_vps": prev_discharge,
    }

    # Out-of-distribution check
    for col, (lo, hi) in FEATURE_BOUNDS.items():
        val = features[col]
        if val != val:  # NaN is allowed for optional features
            continue
        if val < lo or val > hi:
            return ValidatedFeatureResult(
                False,
                None,
                f"Out-of-distribution feature '{col}'={val} (expected [{lo}, {hi}])",
            )

    return ValidatedFeatureResult(True, features, None, warnings)
