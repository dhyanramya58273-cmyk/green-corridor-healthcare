"""
Phase E — Queue Clearance Prediction Service
Green Corridor (Healthcare) — Bengaluru

Loads trained LightGBM + Quantile LightGBM artifacts lazily, validates
camera-derived inputs against the feature schema, handles missing/stale/OOD
inputs gracefully, and returns prediction + uncertainty + provenance.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib
import pandas as pd

from ..core.config import ROOT_DIR
from ml.feature_schema import FEATURE_COLUMNS, MODEL_VERSION, build_and_validate_features

DEFAULT_ARTIFACTS_DIR = ROOT_DIR / "ml" / "artifacts"


class QueueClearanceService:
    def __init__(self, artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR) -> None:
        self._artifacts_dir = artifacts_dir
        self._lock = threading.Lock()
        self._loaded = False
        self._load_error: Optional[str] = None
        self._model: Any = None
        self._q10: Any = None
        self._q90: Any = None
        self._metadata: Optional[Dict[str, Any]] = None
        self._evaluation: Optional[Dict[str, Any]] = None

    def _ensure_loaded(self) -> None:
        with self._lock:
            if self._loaded:
                return
            self._loaded = True
            model_path = self._artifacts_dir / "model_lgbm_v1.joblib"
            q10_path = self._artifacts_dir / "model_quantile_q10.joblib"
            q90_path = self._artifacts_dir / "model_quantile_q90.joblib"
            meta_path = self._artifacts_dir / "model_metadata.json"
            eval_path = self._artifacts_dir / "evaluation_report.json"

            if not model_path.exists() or not meta_path.exists():
                self._load_error = "Trained queue clearance model artifacts not found"
                return

            try:
                self._metadata = json.loads(meta_path.read_text(encoding="utf-8"))
                if self._metadata.get("feature_columns") != FEATURE_COLUMNS:
                    self._load_error = "Incompatible model feature schema"
                    return
                self._model = joblib.load(model_path)
                self._q10 = joblib.load(q10_path) if q10_path.exists() else None
                self._q90 = joblib.load(q90_path) if q90_path.exists() else None
                if eval_path.exists():
                    self._evaluation = json.loads(eval_path.read_text(encoding="utf-8"))
                self._load_error = None
            except Exception as exc:
                self._model = None
                self._load_error = f"Failed to load model artifacts: {exc}"

    def reload(self, artifacts_dir: Optional[Path] = None) -> None:
        with self._lock:
            if artifacts_dir is not None:
                self._artifacts_dir = artifacts_dir
            self._loaded = False
            self._load_error = None
            self._model = None
            self._q10 = None
            self._q90 = None
            self._metadata = None
            self._evaluation = None

    def get_evaluation_report(self) -> Optional[Dict[str, Any]]:
        self._ensure_loaded()
        return self._evaluation

    def predict_from_camera_observation(
        self,
        *,
        camera_available: bool,
        is_stale: bool = False,
        stopped_vehicle_count: Optional[int],
        total_vehicle_count: Optional[int],
        classes: Optional[Dict[str, Optional[int]]],
        usable_lanes: Optional[int],
        downstream_occupancy_pct: Optional[float] = None,
        prev_cycle_discharge_vps: Optional[float] = None,
        data_source: str = "RECORDED_DEMO_FOOTAGE",
    ) -> Dict[str, Any]:
        now_iso = datetime.now(timezone.utc).isoformat()
        self._ensure_loaded()

        if self._model is None:
            return {
                "available": False,
                "predicted_sec": None,
                "uncertainty_low_sec": None,
                "uncertainty_high_sec": None,
                "model_version": MODEL_VERSION,
                "prediction_source": "unavailable",
                "data_source": data_source,
                "predicted_at": now_iso,
                "unavailable_reason": self._load_error or "Model unavailable",
                "warnings": [],
            }

        if not camera_available:
            return {
                "available": False,
                "predicted_sec": None,
                "uncertainty_low_sec": None,
                "uncertainty_high_sec": None,
                "model_version": self._metadata.get("model_version", MODEL_VERSION) if self._metadata else MODEL_VERSION,
                "prediction_source": "unavailable",
                "data_source": data_source,
                "predicted_at": now_iso,
                "unavailable_reason": "Camera observation unavailable",
                "warnings": [],
            }

        if is_stale:
            return {
                "available": False,
                "predicted_sec": None,
                "uncertainty_low_sec": None,
                "uncertainty_high_sec": None,
                "model_version": self._metadata.get("model_version", MODEL_VERSION) if self._metadata else MODEL_VERSION,
                "prediction_source": "unavailable",
                "data_source": data_source,
                "predicted_at": now_iso,
                "unavailable_reason": "Camera observation is stale",
                "warnings": [],
            }

        cls_map = classes or {}
        raw_inputs = {
            "stopped_vehicle_count": stopped_vehicle_count,
            "total_vehicle_count": total_vehicle_count,
            "car_count": cls_map.get("Cars") or 0,
            "motorcycle_count": cls_map.get("Two-wheelers") or 0,
            "bus_count": cls_map.get("Buses") or 0,
            "truck_count": cls_map.get("Trucks") or 0,
            "usable_lanes": usable_lanes,
            "downstream_occupancy_pct": downstream_occupancy_pct,
            "prev_cycle_discharge_vps": prev_cycle_discharge_vps,
        }

        validated = build_and_validate_features(raw_inputs)
        if not validated.valid or validated.features is None:
            return {
                "available": False,
                "predicted_sec": None,
                "uncertainty_low_sec": None,
                "uncertainty_high_sec": None,
                "model_version": self._metadata.get("model_version", MODEL_VERSION) if self._metadata else MODEL_VERSION,
                "prediction_source": "unavailable",
                "data_source": data_source,
                "predicted_at": now_iso,
                "unavailable_reason": validated.reason or "Invalid input features",
                "warnings": validated.warnings,
            }

        X = pd.DataFrame([validated.features], columns=FEATURE_COLUMNS)
        pred_sec = round(float(max(0.5, min(180.0, self._model.predict(X)[0]))), 1)

        low_sec: Optional[float] = None
        high_sec: Optional[float] = None
        if self._q10 is not None and self._q90 is not None:
            margin = float(self._metadata.get("conformal_margin_sec", 0.0)) if self._metadata else 0.0
            raw_low = float(self._q10.predict(X)[0])
            raw_high = float(self._q90.predict(X)[0])
            # Enforce non-crossing quantiles + validation-calibrated conformal margin
            low_sec = round(max(0.5, min(pred_sec, raw_low) - margin), 1)
            high_sec = round(min(180.0, max(pred_sec, raw_high) + margin), 1)

        warnings: List[str] = list(validated.warnings)
        if cls_map.get("Auto-rickshaws") is None:
            warnings.append("Auto-rickshaws unsupported by yolo11n.pt")

        return {
            "available": True,
            "predicted_sec": pred_sec,
            "uncertainty_low_sec": low_sec,
            "uncertainty_high_sec": high_sec,
            "model_version": self._metadata.get("model_version", MODEL_VERSION) if self._metadata else MODEL_VERSION,
            "prediction_source": "lightgbm_sumo_trained",
            "data_source": data_source,
            "predicted_at": now_iso,
            "unavailable_reason": None,
            "warnings": warnings,
        }


queue_clearance_service = QueueClearanceService()
