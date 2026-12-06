"""
Phase I.1 — Adaptive Software-Based Simulated Traffic Signal Controller
Green Corridor (Healthcare) — Bengaluru

Implements a simulation-only signal state machine with safety interlocks:
  NORMAL -> PREPARING -> YELLOW -> ALL_RED -> EMERGENCY_GREEN -> RECOVERY -> NORMAL
And safe recovery back to cross-traffic via YELLOW -> ALL_RED (never direct green-to-green).

All outputs are simulation/advisory only. Physical municipal traffic signals
are never connected or commanded.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

SIGNAL_STATES = (
    "NORMAL",
    "PREPARING",
    "YELLOW",
    "ALL_RED",
    "EMERGENCY_GREEN",
    "RECOVERY",
    "BLOCKED",
    "INSUFFICIENT_DATA",
)

YELLOW_DURATION_SEC = 3.0
ALL_RED_DURATION_SEC = 2.0
TRANSITION_OVERHEAD_SEC = YELLOW_DURATION_SEC + ALL_RED_DURATION_SEC  # 5.0 s
SAFETY_MARGIN_SEC = 5.0
RECOVERY_HOLD_SEC = 2.0
MAX_EMERGENCY_GREEN_SEC = 32.0  # Anti-starvation cap for cross-traffic protection


@dataclass
class SimulatedJunctionSignal:
    junction_id: str
    phase_state: str = "NORMAL"
    active_green_axis: str = "NS"  # "NS", "EW", or "NONE" (during ALL_RED)
    target_approach: Optional[str] = None
    target_mission_id: Optional[str] = None
    phase_elapsed_sec: float = 0.0
    preparation_countdown_sec: Optional[float] = None
    emergency_green_elapsed_sec: float = 0.0
    safety_violations: int = 0
    recovery_next_axis: Optional[str] = None


def axis_for_approach(approach: Optional[str]) -> str:
    if approach in ("North", "South"):
        return "NS"
    if approach in ("East", "West"):
        return "EW"
    return "NONE"


def compute_preparation_lead_time_sec(
    *,
    predicted_clearance_sec: Optional[float],
    uncertainty_high_sec: Optional[float],
    transition_sec: float = TRANSITION_OVERHEAD_SEC,
    safety_margin_sec: float = SAFETY_MARGIN_SEC,
) -> Optional[float]:
    """Phase I fixed-buffer preparation lead time (kept for fair baseline comparison)."""
    if predicted_clearance_sec is None:
        return None
    conservative_clear = float(
        uncertainty_high_sec if uncertainty_high_sec is not None else predicted_clearance_sec
    )
    return round(conservative_clear + transition_sec + safety_margin_sec, 1)


def compute_adaptive_lead_time_sec(
    *,
    predicted_clearance_sec: Optional[float],
    uncertainty_high_sec: Optional[float],
    current_green_axis: str,
    requested_approach: Optional[str],
    cross_traffic_stopped: int = 0,
    emergency_priority: str = "P1",
    downstream_occupancy_pct: Optional[float] = None,
) -> Optional[float]:
    """
    Phase I.1 Adaptive Preparation Timing:
    - Only adds YELLOW + ALL_RED (5.0s) transition overhead when an axis switch is required.
    - Scales uncertainty allowance by emergency priority and conflicting cross-traffic queue.
    - Caps unnecessary early pre-clearing to protect normal cross-street traffic.
    """
    if predicted_clearance_sec is None:
        return None

    pred = max(1.0, float(predicted_clearance_sec))
    hi = float(uncertainty_high_sec) if uncertainty_high_sec is not None else pred
    unc_spread = max(0.0, hi - pred)

    req_axis = axis_for_approach(requested_approach)
    needs_switch = current_green_axis != req_axis and req_axis in ("NS", "EW")
    transition_overhead = TRANSITION_OVERHEAD_SEC if needs_switch else 0.0

    # Priority & cross-traffic damping
    if emergency_priority == "P1":
        unc_weight = 0.35 if cross_traffic_stopped >= 6 else 0.60
        margin = 1.5 if cross_traffic_stopped >= 6 else 2.5
    elif emergency_priority == "P2":
        unc_weight = 0.25 if cross_traffic_stopped >= 6 else 0.40
        margin = 1.0 if cross_traffic_stopped >= 6 else 2.0
    else:  # P3
        unc_weight = 0.15
        margin = 1.0

    # Slight extra lead only if downstream is moderately busy (55..79%)
    ds_adj = 1.5 if (downstream_occupancy_pct is not None and 55.0 <= downstream_occupancy_pct < 80.0) else 0.0

    lead = pred + (unc_weight * unc_spread) + transition_overhead + margin + ds_adj
    return round(max(3.0, min(lead, MAX_EMERGENCY_GREEN_SEC - 2.0)), 1)


def evaluate_signal_state_for_advisory(
    *,
    advisory_state: str,
    approach: Optional[str],
    arrival_eta_sec: Optional[float],
    predicted_clearance_sec: Optional[float],
    uncertainty_high_sec: Optional[float],
    current_phase: str = "NS_GREEN",
    cross_traffic_stopped: int = 0,
    emergency_priority: str = "P1",
    downstream_occupancy_pct: Optional[float] = None,
) -> Tuple[str, Optional[float], str]:
    """
    Maps advisory + adaptive timing inputs into simulated signal priority state &
    preparation countdown without violating phase transition safety.
    """
    req_axis = axis_for_approach(approach)
    cur_axis = "EW" if "EW" in current_phase else "NS"

    if advisory_state == "BLOCKED":
        return "BLOCKED", None, f"{current_phase} (Hold: Downstream Blocked)"
    if advisory_state == "INSUFFICIENT_DATA":
        return "INSUFFICIENT_DATA", None, f"{current_phase} (Awaiting Reliable Data)"
    if advisory_state == "PASSED":
        return "RECOVERY", None, f"{req_axis}_RECOVERY (Withdrawing Priority)"
    if advisory_state == "HOLD":
        return "NORMAL", None, f"{current_phase} (Held for Conflict)"

    lead_sec = compute_adaptive_lead_time_sec(
        predicted_clearance_sec=predicted_clearance_sec,
        uncertainty_high_sec=uncertainty_high_sec,
        current_green_axis=cur_axis,
        requested_approach=approach,
        cross_traffic_stopped=cross_traffic_stopped,
        emergency_priority=emergency_priority,
        downstream_occupancy_pct=downstream_occupancy_pct,
    )
    if arrival_eta_sec is None or lead_sec is None:
        return "NORMAL", None, current_phase

    countdown = round(max(0.0, arrival_eta_sec - lead_sec), 1)
    if advisory_state == "RECOVERING":
        return "PREPARING", countdown, f"{req_axis}_PREPARING (Recovering)"
    if advisory_state == "PREPARE":
        if arrival_eta_sec <= TRANSITION_OVERHEAD_SEC + 2.0:
            return "EMERGENCY_GREEN", 0.0, f"{req_axis}_EMERGENCY_GREEN (Simulated)"
        return "PREPARING", countdown, f"{req_axis}_PREPARING"
    if advisory_state == "APPROACHING":
        return ("PREPARING" if countdown <= 8.0 else "NORMAL"), countdown, current_phase
    return "NORMAL", countdown, current_phase


class SignalStateMachine:
    """
    Authoritative finite-state machine for SUMO TraCI & unit-tested signal
    safety transitions:
      NORMAL -> PREPARING -> YELLOW -> ALL_RED -> EMERGENCY_GREEN -> RECOVERY -> (YELLOW -> ALL_RED) -> NORMAL
    Guarantees conflicting green phases never occur directly without YELLOW + ALL_RED.
    """

    def __init__(self, junction_id: str, max_emergency_green_sec: float = MAX_EMERGENCY_GREEN_SEC) -> None:
        self.state = SimulatedJunctionSignal(junction_id=junction_id)
        self.max_emergency_green_sec = max_emergency_green_sec
        self._last_green_axis: str = "NS"
        self._transition_target_axis: Optional[str] = None

    def _set_green_axis(self, next_axis: str) -> None:
        s = self.state
        if next_axis in ("NS", "EW") and self._last_green_axis in ("NS", "EW") and next_axis != self._last_green_axis:
            # Direct green-to-green without passing through ALL_RED is a safety violation
            if s.active_green_axis != "NONE":
                s.safety_violations += 1
        s.active_green_axis = next_axis
        if next_axis in ("NS", "EW"):
            self._last_green_axis = next_axis

    def step(
        self,
        *,
        dt_sec: float,
        request_active: bool,
        target_approach: Optional[str],
        target_mission_id: Optional[str],
        arrival_eta_sec: Optional[float],
        lead_time_sec: Optional[float],
        downstream_blocked: bool = False,
        gps_valid: bool = True,
    ) -> SimulatedJunctionSignal:
        s = self.state
        s.phase_elapsed_sec += dt_sec
        req_axis = axis_for_approach(target_approach)

        if s.active_green_axis not in ("NS", "EW", "NONE"):
            s.safety_violations += 1

        if s.phase_state == "EMERGENCY_GREEN":
            s.emergency_green_elapsed_sec += dt_sec
        else:
            s.emergency_green_elapsed_sec = 0.0

        # Anti-starvation cap or withdrawal trigger (GPS loss, cancel, arrival, downstream block)
        timed_out = s.phase_state == "EMERGENCY_GREEN" and s.emergency_green_elapsed_sec >= self.max_emergency_green_sec
        if not request_active or not gps_valid or downstream_blocked or timed_out:
            if s.phase_state == "EMERGENCY_GREEN":
                # Begin safe recovery back to cross-traffic axis
                s.phase_state = "RECOVERY"
                s.recovery_next_axis = "EW" if s.active_green_axis == "NS" else "NS"
                self._transition_target_axis = s.recovery_next_axis
                s.phase_elapsed_sec = 0.0
            elif s.phase_state == "PREPARING":
                s.phase_state = "NORMAL"
                s.target_approach = None
                s.target_mission_id = None
                s.phase_elapsed_sec = 0.0
            elif s.phase_state == "RECOVERY":
                if s.phase_elapsed_sec >= RECOVERY_HOLD_SEC:
                    s.phase_state = "YELLOW"
                    s.phase_elapsed_sec = 0.0
            elif s.phase_state == "YELLOW":
                if s.phase_elapsed_sec >= YELLOW_DURATION_SEC:
                    s.phase_state = "ALL_RED"
                    self._set_green_axis("NONE")
                    s.phase_elapsed_sec = 0.0
            elif s.phase_state == "ALL_RED":
                if s.phase_elapsed_sec >= ALL_RED_DURATION_SEC:
                    next_ax = self._transition_target_axis or "NS"
                    self._set_green_axis(next_ax)
                    s.phase_state = "NORMAL"
                    s.target_approach = None
                    s.target_mission_id = None
                    s.recovery_next_axis = None
                    self._transition_target_axis = None
                    s.phase_elapsed_sec = 0.0
            s.preparation_countdown_sec = None
            return s

        # Active valid emergency request
        s.target_approach = target_approach
        s.target_mission_id = target_mission_id
        if arrival_eta_sec is not None and lead_time_sec is not None:
            s.preparation_countdown_sec = round(max(0.0, arrival_eta_sec - lead_time_sec), 1)
        else:
            s.preparation_countdown_sec = None

        if s.phase_state == "NORMAL":
            if (
                arrival_eta_sec is not None
                and lead_time_sec is not None
                and arrival_eta_sec <= lead_time_sec + 12.0
            ):
                s.phase_state = "PREPARING"
                s.phase_elapsed_sec = 0.0
        elif s.phase_state == "PREPARING":
            if (
                arrival_eta_sec is not None
                and lead_time_sec is not None
                and arrival_eta_sec <= lead_time_sec
            ):
                if s.active_green_axis == req_axis:
                    s.phase_state = "EMERGENCY_GREEN"
                    s.phase_elapsed_sec = 0.0
                else:
                    self._transition_target_axis = req_axis if req_axis in ("NS", "EW") else "NS"
                    s.phase_state = "YELLOW"
                    s.phase_elapsed_sec = 0.0
        elif s.phase_state == "YELLOW":
            if s.phase_elapsed_sec >= YELLOW_DURATION_SEC:
                s.phase_state = "ALL_RED"
                self._set_green_axis("NONE")
                s.phase_elapsed_sec = 0.0
        elif s.phase_state == "ALL_RED":
            if s.phase_elapsed_sec >= ALL_RED_DURATION_SEC:
                target_ax = self._transition_target_axis or (req_axis if req_axis in ("NS", "EW") else "NS")
                self._set_green_axis(target_ax)
                s.phase_state = "EMERGENCY_GREEN"
                self._transition_target_axis = None
                s.phase_elapsed_sec = 0.0
        elif s.phase_state == "RECOVERY":
            if s.phase_elapsed_sec >= RECOVERY_HOLD_SEC:
                s.phase_state = "NORMAL"
                s.phase_elapsed_sec = 0.0

        return s
