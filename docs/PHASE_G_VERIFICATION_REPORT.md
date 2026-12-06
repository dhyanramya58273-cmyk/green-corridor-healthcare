# Phase G — Complete System Verification Report

**Project:** Green Corridor (Healthcare) — Bengaluru  
**Team:** Shadow Stack

## 1. Problems Discovered & Corrections Implemented

| Area | Problem Discovered | Root Cause | Fix & Modified File |
| --- | --- | --- | --- |
| Upcoming Junction Detection | 250 m cross-track threshold could falsely match parallel/service roads; Stage 2 did not check opposite travel heading or off-route distance; Stage 1 had a wide 3.5 km cone without arterial bearing check. | Loose geometric thresholds in `detect_upcoming_junctions_for_mission`. | Tightened Stage 2 cross-track to `65.0 m`, added `80.0 m` off-route and `> 75°` opposite-heading rejection, tightened Stage 1 to `1500 m` + `25°` cone + arterial `road_bearings` alignment (`backend/services/corridor_advisory_service.py`). |
| Camera Freshness | `VideoStreamWorker.snapshot()` did not flag stale frames if a worker paused or stopped producing frames. | Missing `_last_frame_mono` timestamp tracking. | Added `_last_frame_mono` and `is_stale` (`> 15.0 s`) + `STALE` status handling (`backend/services/camera_vision_service.py`). |
| Officer Overview Page | Hardcoded `Camera Unavailable`, `Junctions Under Priority = 0`, and `Unavailable` junction cards. | Overview page was not reading `state.junctionSummaries` or `j.cameraConnected`. | Connected real active advisory counts and live junction/camera status (`frontend/officer/pages/overview.js`). |
| Officer Fleet Detail | Raw enum string `DEDICATED_VEHICLE_GPS` shown without `(Simulated)` label. | `renderDetail` printed `amb.gpsSource` directly. | Mapped to `Vehicle GPS (Simulated)` / `Vehicle GPS` / `Phone GPS` (`frontend/officer/pages/fleet.js`). |

## 2. Measured Performance (Ryzen AI 7 Laptop, 16 GB RAM, CPU Inference)
- **All 7 Traffic Videos (`videos/*.mp4`):** All 7 files opened (`ok=True`), detected `2–11` vehicles per frame, and encoded `38.1–51.3 KB` annotated JPEGs.
- **YOLO11n + ByteTrack CPU Latency (downscaled 640px width, `imgsz=416`):** Cold first-frame load `6922.0 ms`; warm inference **`172.0–203.0 ms`** on 4K sources (`468.0 ms` on final clip).
- **LightGBM + Conformal Quantile Inference:** Cold first-load + predict `2171.68 ms` (`pred=17.4s [12.6, 21.5]`).
- **4 Simultaneous Virtual GPS Devices + Officer WebSocket Sync:** `4-device API mean = 7.36 ms`, `WS end-to-end mean = 7.81 ms`, `RSS = 514.1 MB`.

## 3. Verification Status Breakdown

### PASSED
- Full backend, virtual GPS, computer vision, AI model, and predictive advisory regression suite (`pytest`: **43 tests** across Phases 2, 3, 3.1, C, D, E, F, G — verified in latest run).
- Frontend JavaScript syntax checks (`node --check` on all **21** non-vendor `.js` files).
- All **7** `.mp4` traffic videos processed with real YOLO + ByteTrack detection and JPEG annotation.
- Leakage-free LightGBM + split-conformal quantile model evaluation (`107` held-out SUMO test rows: `MAE = 2.070 s`, `RMSE = 3.751 s`, `R² = 0.7193`, calibrated `[q10, q90]` coverage `87.85%`).
- Security checks: `.env` and secret files blocked, public config hides private keys, RBAC blocks drivers from officer/camera/AI endpoints, HMAC v2 prevents device telemetry replay/tampering.

### PARTIALLY VERIFIED
- **Officer & Driver UIs:** Verified via API/WebSocket integration tests and `node --check` syntax checks across all 21 JS modules; live visual DOM rendering in a browser was not automated.

### NOT VERIFIED / BLOCKED
- **Automated Browser E2E (Playwright):** `playwright` Python package is not installed in this environment (`No module named 'playwright'`).
- **Physical ESP32 + NEO-6M Hardware:** No physical hardware or `arduino-cli` present in this environment.
- **Live Real-World Field Labels & Municipal Signals:** `real_world_labels_available` is `false`; physical municipal traffic signal controllers are out of scope and not connected.

## 4. Remaining Limitations
- `Auto-rickshaws` are not supported by standard `yolo11n.pt` COCO weights (displayed as `—`).
- Queue clearance model is trained and evaluated solely on SUMO 1.28.0 simulated data (`high` congestion test slice has `9` rows).
- Live Supabase Auth login and browser UI walkthrough should be performed manually against `python run_server.py`.
