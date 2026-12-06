"""
Structured Traffic Observation Store — Phase D
Green Corridor (Healthcare) — Bengaluru

Stores timestamped camera-derived traffic observations from recorded demo footage
in a dedicated JSONL file (`data/traffic_observations.jsonl`), strictly separated
from live operational Supabase mission tables.

Rules:
- Always tags `footage_source = "RECORDED_DEMO_FOOTAGE"` and `is_live_cctv = False`.
- Never fabricates queue-clearance-time training labels.
- Thread-safe and bounded read support for inspection and future model training prep.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..core.config import ROOT_DIR

DEFAULT_OBSERVATIONS_PATH = ROOT_DIR / "data" / "traffic_observations.jsonl"


class TrafficObservationStore:
    def __init__(self, file_path: Path = DEFAULT_OBSERVATIONS_PATH) -> None:
        self._path = file_path
        self._lock = threading.Lock()
        self._last_written: Dict[str, float] = {}

    def record_observation(
        self,
        *,
        junction_id: str,
        approach_id: str,
        video_filename: str,
        loop_count: int,
        total_vehicles: int,
        stopped_vehicles: int,
        moving_vehicles: int,
        vehicle_classes: Dict[str, Optional[int]],
        downstream_occupancy_pct: Optional[float],
        min_interval_sec: float = 2.0,
        now_monotonic: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """Append a structured observation if `min_interval_sec` has elapsed."""
        import time

        ts_mono = now_monotonic if now_monotonic is not None else time.monotonic()
        key = f"{junction_id}:{approach_id}"

        with self._lock:
            prev = self._last_written.get(key)
            if prev is not None and (ts_mono - prev) < min_interval_sec:
                return None

            if stopped_vehicles >= 12 or (total_vehicles > 0 and stopped_vehicles / total_vehicles >= 0.7):
                condition = "Congested"
            elif stopped_vehicles >= 5 or total_vehicles >= 10:
                condition = "Moderate"
            else:
                condition = "Light"

            record: Dict[str, Any] = {
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "footage_source": "RECORDED_DEMO_FOOTAGE",
                "is_live_cctv": False,
                "junction_id": junction_id,
                "approach_id": approach_id,
                "video_filename": video_filename,
                "loop_count": loop_count,
                "total_vehicles": total_vehicles,
                "stopped_vehicles": stopped_vehicles,
                "moving_vehicles": moving_vehicles,
                "vehicle_classes": vehicle_classes,
                "downstream_occupancy_pct": downstream_occupancy_pct,
                "observed_condition": condition,
            }

            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")

            self._last_written[key] = ts_mono
            return record

    def read_recent(self, limit: int = 50, junction_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            if not self._path.exists():
                return []
            lines = self._path.read_text(encoding="utf-8").splitlines()

        items: List[Dict[str, Any]] = []
        for raw in reversed(lines):
            if not raw.strip():
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if junction_id and obj.get("junction_id") != junction_id:
                continue
            items.append(obj)
            if len(items) >= limit:
                break
        return items

    def reset_for_tests(self, path: Optional[Path] = None) -> None:
        with self._lock:
            if path is not None:
                self._path = path
            self._last_written.clear()


observation_store = TrafficObservationStore()
