"""
Phase F — Persistent Deduplicated AI Advisory History Store
Green Corridor (Healthcare) — Bengaluru

Records explainable AI corridor advisories in `data/ai_advisory_history.jsonl`
(strictly separated from live operational mission tables and from model training
datasets). Deduplicates consecutive identical `(mission_id, junction_id, approach, state)`
entries so polling does not create duplicate decision logs.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..core.config import ROOT_DIR

DEFAULT_ADVISORY_HISTORY_PATH = ROOT_DIR / "data" / "ai_advisory_history.jsonl"


class AdvisoryHistoryStore:
    def __init__(self, file_path: Path = DEFAULT_ADVISORY_HISTORY_PATH) -> None:
        self._path = file_path
        self._lock = threading.Lock()
        self._last_state_by_key: Dict[str, str] = {}

    def record_advisory(self, adv: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Persist advisory event only when `(mission_id, junction_id, approach)`
        transitions to a new `state` (prevents repeated duplicate decision events).
        """
        mission_id = str(adv.get("mission_id") or "")
        junction_id = str(adv.get("junction_id") or "")
        approach = str(adv.get("approach") or "UNKNOWN")
        state = str(adv.get("state") or "INSUFFICIENT_DATA")
        key = f"{mission_id}:{junction_id}:{approach}"

        with self._lock:
            if self._last_state_by_key.get(key) == state:
                return None

            entry = {
                "id": f"ADV-{datetime.now(timezone.utc).strftime('%H%M%S%f')[:10]}",
                "timestamp": adv.get("evaluated_at") or datetime.now(timezone.utc).isoformat(),
                "mission_id": mission_id,
                "mission_code": adv.get("mission_code"),
                "ambulance_id": adv.get("ambulance_id"),
                "ambulance_code": adv.get("ambulance_code"),
                "junction_id": junction_id,
                "junction_name": adv.get("junction_name"),
                "approach": approach,
                "arrival_eta_sec": adv.get("arrival_eta_sec"),
                "eta_is_planning_estimate": bool(adv.get("eta_is_planning_estimate", False)),
                "queue_prediction_sec": adv.get("predicted_queue_clearance_sec"),
                "uncertainty_low_sec": adv.get("uncertainty_low_sec"),
                "uncertainty_high_sec": adv.get("uncertainty_high_sec"),
                "data_provenance": adv.get("data_provenance"),
                "is_simulated": bool(adv.get("is_simulated", False)),
                "model_version": adv.get("model_version"),
                "recommendation": state,
                "reason": adv.get("reason"),
            }

            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")

            self._last_state_by_key[key] = state
            return entry

    def read_recent(self, limit: int = 50, junction_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            if not self._path.exists():
                return []
            lines = self._path.read_text(encoding="utf-8").splitlines()

        out: List[Dict[str, Any]] = []
        for raw in reversed(lines):
            if not raw.strip():
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if junction_id and obj.get("junction_id") != junction_id:
                continue
            out.append(obj)
            if len(out) >= limit:
                break
        return out

    def reset_for_tests(self, path: Optional[Path] = None) -> None:
        with self._lock:
            if path is not None:
                self._path = path
            self._last_state_by_key.clear()


advisory_history_store = AdvisoryHistoryStore()
