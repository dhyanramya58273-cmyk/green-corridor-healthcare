# Dataset Card — Bengaluru Queue Clearance SUMO Dataset

- **Dataset File:** `ml/datasets/sumo_queue_clearance.csv`
- **Generator:** `ml/generate_sumo_dataset.py` (Eclipse SUMO 1.28.0 + TraCI)
- **Data Source:** `sumo_simulated` (microscopic traffic simulation; **not** real-world field labels)
- **Total Validated Rows:** `656` across `36` independent simulation runs (`SUMO_RUN_01` .. `SUMO_RUN_36`)
- **Audit Results (`ml/validate_dataset.py`):** `0` exact duplicates removed, `0` invalid rows removed.

## Target Definition
- **`queue_clearance_sec`:** Exact measured simulation time (in seconds) from green signal onset until every vehicle in the initial stopped queue (`speed < 0.5 m/s` on approach `S_in`) has exited the approach edge. Incomplete/censored cycles are excluded rather than fabricated.
- **Target Distribution:** `min = 2.0 s`, `p50 = 12.0 s`, `mean = 13.20 s`, `p90 = 22.0 s`, `max = 50.0 s`, `std = 7.32 s`.

## Scenario & Lane Coverage
- **Lane Configurations:** 1-lane (`158` rows), 2-lane (`337` rows), 3-lane (`161` rows).
- **Congestion Levels:** `low` (`356`), `medium` (`269`), `high` (`31`).
- **Vehicle Types:** `car`, `motorcycle`, `bus`, `truck` (matching the 4 classes detected by `yolo11n.pt` in Phase D).
- **Downstream Conditions:** Includes normal exit flow and downstream-congested runs, plus controlled missingness (`17.53%` `NaN` in `downstream_occupancy_pct` and `0.91%` `NaN` in `prev_cycle_discharge_vps`) so models handle absent downstream sensors without fabricated defaults.

## Splitting & Leakage Prevention
- **Method:** `GroupShuffleSplit` grouped by `simulation_run_id` (`random_state = 42`).
- **Splits:** Train `439` rows (`24` runs) / Validation `110` rows (`6` runs) / Independent Test `107` rows (`6` runs).
- **Guarantee:** Zero shared `simulation_run_id` across train, validation, and test sets.
