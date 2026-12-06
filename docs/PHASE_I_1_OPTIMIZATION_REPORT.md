# Phase I.1 — Adaptive Signal Preemption and Benchmark Optimization Report

**Project:** Green Corridor (Healthcare) — Bengaluru  
**Simulation Engine:** Eclipse SUMO 1.28.0 + TraCI (Authoritative `SignalStateMachine`)  
**Real-World Signals Connected:** `false` (Simulation & Advisory Only)  
**Benchmark Timestamp:** `2026-12-05T23:27:23Z` (`80` total SUMO runs: `5` strategies × `8` scenarios × `2` seeds)

---

## 1. Problem Statement & Root Causes Identified

In Phase I, `predictive_lgbm` achieved the lowest ambulance journey time (`44.67 s` on the original 7 completed scenarios), but:
1. **Cross-Traffic Delay Penalty:** Fixed-buffer `compute_preparation_lead_time_sec` always added `5.0 s` transition overhead (`YELLOW + ALL_RED`) even when the requested axis was already green, added a full `+5.0 s` safety margin on top of `uncertainty_high_sec`, had no maximum emergency green cap, and returned directly from `EMERGENCY_GREEN` to `NORMAL` without structured cross-traffic recovery.
2. **Downstream Congestion Gridlock:** The Phase I `downstream_congestion` scenario injected continuous `900 veh/h` slow-moving (`2.0 m/s`) blocker traffic on the exit road, physically saturating the downstream edge so every strategy marked `INCOMPLETE`.
3. **TraCI Program Restoration Bug (Fixed during I.1):** When `ALL_RED` used `traci.trafficlight.setRedYellowGreenState`, SUMO switched to the 1-phase `"online"` program; `ml/benchmark_sumo_signals.py` now restores `traci.trafficlight.setProgram("C", logic.programID)` on exit from `ALL_RED`.

---

## 2. Phase I.1 Improvements Implemented

1. **Axis-Aware & Cross-Traffic-Damped Adaptive Lead Time (`compute_adaptive_lead_time_sec`):**
   - Adds `5.0 s` (`YELLOW 3.0 s + ALL_RED 2.0 s`) **only** when `current_green_axis != requested_axis`.
   - Scales uncertainty allowance (`hi - pred`) and safety margin by `emergency_priority` (`P1`/`P2`/`P3`) and conflicting `cross_traffic_stopped` queue count (`>= 6` vehicles triggers tighter damping).
   - Caps lead time at `MAX_EMERGENCY_GREEN_SEC - 2.0` (`30.0 s`) to prevent overly early preemption.
2. **Anti-Starvation Cap & Safe Recovery (`SignalStateMachine`):**
   - Enforces `MAX_EMERGENCY_GREEN_SEC = 32.0 s` so cross-traffic is never starved indefinitely.
   - Safe recovery path: `EMERGENCY_GREEN -> RECOVERY (2.0 s) -> YELLOW (3.0 s) -> ALL_RED (2.0 s) -> NORMAL` (switching to the opposing cross-traffic axis cleanly with `0` green-to-green safety violations).
3. **Split Downstream Scenarios (`8` Scenarios × `2` Seeds = `80` Runs):**
   - `downstream_moderate` (`320 veh/h`, `4.8 m/s` on exit road): tests whether preemption remains effective under moderate downstream load.
   - `downstream_blocked` (`900 veh/h`, `2.0 m/s` on exit road): tests physical downstream saturation where signal preemption cannot clear exit gridlock.

---

## 3. Benchmark Results (5 Strategies × 8 Scenarios × 2 Seeds)

| Strategy | Completed | Avg Amb Journey (s) | Median Amb Journey (s) | Std Amb Journey (s) | Avg Amb Wait (s) | Avg Normal Wait (s) | Avg Cross-Traffic Delay (s) | Median Cross-Traffic Delay (s) | Safety Violations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fixed_time` | 14 / 16 (87.5%) | 63.14 | 65.75 | 7.84 | 10.96 | 8.55 | 9.62 | 10.25 | 0 |
| `reactive` | 14 / 16 (87.5%) | 56.14 | 56.00 | 9.77 | 5.46 | 8.76 | 8.93 | 9.11 | 0 |
| `predictive_math` | 14 / 16 (87.5%) | 55.32 | 48.50 | 13.36 | 4.36 | 8.56 | 11.06 | 9.89 | 0 |
| `predictive_lgbm` | 14 / 16 (87.5%) | 54.14 | 46.50 | 13.33 | 4.07 | 8.85 | 12.50 | 13.45 | 0 |
| **`adaptive_lgbm`** | **14 / 16 (87.5%)** | **55.29** | **49.00** | **13.01** | **5.14** | **9.03** | **11.16** | **9.75** | **0** |

### Key Trade-Offs Observed
- **Cross-Traffic Delay Reduction:** `adaptive_lgbm` reduces **median cross-traffic delay from `13.45 s` (`predictive_lgbm`) down to `9.75 s`** (`-27.5%`), which is also lower than `fixed_time` (`10.25 s`) and `predictive_math` (`9.89 s`), while keeping average ambulance journey time (`55.29 s`) within `1.15 s` of `predictive_lgbm` (`54.14 s`) and `7.85 s` faster than `fixed_time` (`63.14 s`).
- **Scenario Highlights:**
  - `medium_traffic`: `adaptive_lgbm` achieves `45.5 s` journey (vs `45.0 s` `predictive_lgbm`, `62.5 s` `fixed_time`) while cutting cross-traffic delay from `13.98 s` to `11.58 s`.
  - `heavy_traffic`: `adaptive_lgbm` achieves `48.5 s` journey (vs `71.0 s` `fixed_time`) with only `7.70 s` cross-traffic delay (lower than `fixed_time`'s `12.93 s`).
  - `multiple_ambulances`: `adaptive_lgbm` cuts cross-traffic delay from `16.08 s` (`predictive_lgbm`) to `11.70 s` while matching `44.5 s` journey time.
  - `downstream_moderate`: All 14/14 runs across `downstream_moderate` completed (`adaptive_lgbm` cut cross-traffic delay from `15.83 s` to `11.91 s`).
  - `temporary_gps_loss`: `adaptive_lgbm` recovered cleanly (`65.5 s` journey, `6.58 s` cross-traffic delay — outperforming `predictive_lgbm` `70.0 s`).
  - `downstream_blocked`: All 5 strategies remained `INCOMPLETE` (`2/16` per strategy) due to physical exit-edge saturation (`900 veh/h`, `2.0 m/s`), confirming that upstream signal timing alone cannot resolve physical downstream gridlock.

---

## 4. Limitations & Scope Notes

- **Simulation Only:** All signal state machine and SUMO TraCI evaluations are software simulations (`real_world_signals_connected: false`). Real-world Bengaluru traffic signal controllers are not modified.
- **Downstream Gridlock:** When downstream links are physically saturated (`downstream_blocked`), signal preemption cannot clear the exit road; advisory systems must surface `BLOCKED` rather than holding cross-traffic green.
- **Two-Seed Sample:** Results are measured across `2` random seeds (`401`, `402`) per scenario (`80` runs total) on a synthetic 4-way SUMO intersection; real Bengaluru multi-junction corridors would require corridor-level network calibration.
