# Phase I — Intelligent Traffic Signal Simulation & Performance Report

**Simulation Engine:** Eclipse SUMO 1.28.0 + TraCI  
**Benchmark Script:** `ml/benchmark_sumo_signals.py`  
**Artifacts:** `ml/artifacts/phase_i_benchmark_results.csv`, `ml/artifacts/phase_i_benchmark_report.json`, `ml/artifacts/plots/phase_i_benchmark_comparison.png`

> **Scope Notice:** All traffic signal states, phase transitions, and benchmark metrics below are **simulation-only**. Physical municipal traffic signals are not connected (`real_world_signals_connected: false`).

## 1. Signal Controller & Safety State Machine
Implemented in `backend/services/signal_simulation_service.py`:
- **Safe Transition Sequence:** `NORMAL -> PREPARING -> YELLOW (3.0 s) -> ALL_RED (2.0 s) -> EMERGENCY_GREEN -> RECOVERY (4.0 s) -> NORMAL`.
- **Preparation Lead Time:** `uncertainty_high_sec (or predicted_sec) + 5.0 s transition overhead + 5.0 s safety margin`.
- **Safety Interlocks:** Conflicting greens are prevented (`safety_violations = 0` across all 28 benchmark runs), and priority is immediately withdrawn on GPS loss, mission cancellation, hospital arrival, or downstream congestion (`>= 80%`).

## 2. Fair 4-Way SUMO TraCI Benchmark Results (Identical Demand, Routes & Seeds)
Evaluated across 7 scenarios (`low_traffic`, `medium_traffic`, `heavy_traffic`, `multiple_ambulances`, `conflicting_approaches`, `downstream_congestion`, `temporary_gps_loss` — `28` total runs):

| Strategy | Completed / Total | Avg Amb Wait (s) | Avg Amb Journey (s) | Avg Normal Wait (s) | Avg Cross-Traffic Delay (s) | Safety Violations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **A. Fixed Time** | `6 / 7` | `10.42 s` | `63.42 s` | `8.35 s` | `9.29 s` | `0` |
| **B. Reactive (`<= 120m`)** | `6 / 7` | `1.67 s` | `51.25 s` | `7.04 s` | `10.20 s` | `0` |
| **C. Predictive Math** | `6 / 7` | `0.00 s` | `45.50 s` | `7.37 s` | `12.75 s` | `0` |
| **D. Predictive LightGBM** | `6 / 7` | `0.00 s` | `44.67 s` | `8.12 s` | `15.64 s` | `0` |

### Key Observations & Honest Tradeoffs
- **Ambulance Waiting & Journey Time:** Predictive LightGBM achieved **`0.00 s`** average junction wait and the fastest average journey (**`44.67 s`** vs `63.42 s` Fixed Time and `51.25 s` Reactive).
- **Temporary GPS Loss (`[132s..147s]`):** Reactive preemption missed its close-range trigger during GPS dropout (`66.0 s` journey, `9.0 s` wait), whereas Predictive Math and Predictive LightGBM prepared before the dropout (`45.0 s`, `0.0 s` wait).
- **Cross-Traffic Delay Tradeoff:** Early predictive green holding increased average cross-street delay (`15.64 s` vs `9.29 s` Fixed Time).
- **Incomplete Scenario Reported Honestly:** `downstream_congestion` (`1 / 7` per strategy) ended `INCOMPLETE` across all 4 strategies because the `900 veh/h` slow downstream blocker edge physically gridlocked `N_out` within the `360 s` window.
