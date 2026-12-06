# Green Corridor (Healthcare) — Project Progress & Remaining Work

**Team:** Shadow Stack • **City:** Bengaluru • **Scope:** Ambulance-exclusive emergency response & traffic coordination

## 1. Completed Work

### Phase 1 & Phase 2 — Core Platform, Auth, Routing & Sync
- **Supabase Auth & PostgreSQL (RLS):** Permanent driver-to-ambulance assignments (`109 -> AMB-BLR-01 -> GPS-001`, `102 -> AMB-BLR-02 -> GPS-002`, `045 -> AMB-BLR-03 -> GPS-003`, `105 -> AMB-BLR-04 -> GPS-004`) and officer account (`OFF-001`) preserved across emergency activation, completion, cancellation, logout, and page refresh.
- **Two-Stage Emergency Workflow:** Mode A (`RESPOND` without destination -> `AT_EMERGENCY_LOCATION` -> `TRANSPORT` under same mission ID) and Mode B (`TRANSPORT` direct to verified Bengaluru hospital) with immediate route cleanup on cancel/complete.
- **OSRM Road Routing & Navigation:** Verified Bengaluru hospital directory, road-only OSRM polylines, ETA/distance calculation, turn-by-turn maneuver instructions, progressive route shortening, controlled rerouting, recenter/follow-vehicle controls, and browser voice guidance.
- **Real-Time WebSocket Synchronization:** Authenticated `/ws` connections for Driver App and Officer Dashboard with driver-to-driver isolation.

### Phase 3 — Dedicated Vehicle GPS Integration (Backend & Firmware)
- **HMAC-SHA256 v2 Device Telemetry (`POST /api/v1/devices/telemetry`):** Replay protection (`sequence_number`), timestamp ordering, plausibility speed checks (`<= 180 km/h`), revocation support, and device registry.
- **GPS Source Manager:** Primary Dedicated Vehicle GPS + Smartphone GPS fallback when stale + 2-fix hysteresis recovery (`dedicated_gps_recovery_fixes`).
- **ESP32 Firmware Preserved:** `hardware/esp32_emergency_gps_tracker.ino` remains intact for physical hardware deployments.

### Phase C — Virtual GPS Integration & Testing
- **Simulated Telemetry Flagging (`is_simulated`):** Propagated through `DeviceTelemetryIn`, `GpsTelemetryOut`, `GpsSourceStatusOut`, HMAC v2 canonical signing (`|SIM` suffix when `is_simulated=True`, preventing flag tampering while preserving hardware `is_simulated=False` compatibility), Driver App settings (`Vehicle GPS (Simulated)`), and Officer Dashboard (`city-map.js` / `officer.js`).
- **OSRM Road-Following Virtual GPS Client (`scripts/dev_gps_device_client.py`):** Supports `GPS-001`..`GPS-004` simultaneously along real Bengaluru OSRM road polylines with real segment bearings, configurable speed/interval, and `--disconnect-after` / `--resume-after` for fallback/recovery testing.
- **Automated Virtual GPS Tests (`tests/test_phase_c_virtual_gps.py`):** Covers HMAC v2 `is_simulated` tamper rejection, OSRM polyline bearing/interpolation, 4-device independent WebSocket sync, and disconnect -> fallback -> 2-fix recovery.

### Phase D — Camera-Based Traffic Detection & Junction Monitoring
- **Video Auto-Discovery & Demo Tagging (`backend/services/camera_vision_service.py`):** Discovers `.mp4`/`.avi`/`.mov`/`.mkv`/`.webm` files in `videos/` regardless of filename and tags all outputs `RECORDED_DEMO_FOOTAGE` (`is_live_cctv: false`).
- **Shared YOLO + ByteTrack Workers:** Runs at most one background `VideoStreamWorker` per unique video file (downscaled to max `640px` width, `yolo11n.pt` at `imgsz=416`, ~4 FPS) with clean tracker resets on continuous video loops, moving vs stopped differentiation, and multi-junction sharing.
- **Honest Classification & Downstream Regions:** Detects `Cars`, `Two-wheelers`, `Buses`, and `Trucks`; displays `—` for `Auto-rickshaws` (unsupported by `yolo11n.pt`) and for `Downstream condition` unless a `downstream_roi` is explicitly configured.
- **Structured Observation Logging (`backend/services/traffic_observation_store.py`):** Appends timestamped counts, stopped queues, approach IDs, and observed conditions to `data/traffic_observations.jsonl` without fabricating clearance-time labels.
- **Junction Control UI Integration (`frontend/officer/pages/junctions.js`, `backend/api/cameras.py`):** Connects live detection counts, classification table, density bars, annotated JPEG stream, and per-approach video assignment selector while preserving the approved layout.

### Phase E — AI Queue Clearance Model Training, Evaluation & Integration
- **Officer Header Shortcut (`frontend/officer/index.html`, `frontend/officer/officer.js`):** Added compact `Open Driver App` button opening `/driver` in a new tab while preserving separate officer/driver authentication.
- **SUMO Dataset & Validation (`ml/generate_sumo_dataset.py`, `ml/validate_dataset.py`, `DATASET_CARD.md`):** Generated `656` measured queue-clearance events across `36` independent SUMO 1.28.0 runs (1–3 lanes, mixed classes, downstream congestion, controlled `NaN` missingness).
- **Model Training & Evaluation (`ml/train_and_evaluate.py`, `MODEL_CARD.md`, `docs/PHASE_E_EVALUATION_REPORT.md`):** Trained and compared Mathematical Baseline (`MAE 3.056s`, `R² 0.5464`), LightGBM (`MAE 2.070s`, `R² 0.7193`), and Quantile LightGBM (`q10`/`q50`/`q90`, `70.09%` coverage, `4.083s` mean width) on `107` group-held-out test rows (`GroupShuffleSplit` by `simulation_run_id`).
- **Backend & Dashboard Integration (`backend/services/queue_clearance_service.py`, `backend/api/officers.py`, `junctions.js`, `analytics.js`):** Wired input-validated inference (with stale/missing/OOD handling) to Junction Control and real evaluation metrics to AI Analytics.

### Phase F — Predictive Green Corridor Preparation & Explainable AI Advisory Logic
- **Conformal Quantile Calibration (`ml/train_and_evaluate.py`, `backend/services/queue_clearance_service.py`):** Enforced non-crossing quantiles (`q10 <= q50 <= q90`) and added validation-only split-conformal margin (`+0.835 s`), raising empirical test interval coverage from `70.09%` to `87.85%` (`5.753 s` mean width).
- **Upcoming Junction Detection & ETA (`backend/services/corridor_advisory_service.py`):** Stage 2 OSRM polyline projection (excluding passed/behind junctions) and Stage 1 destination-free heading-cone detection (`INSUFFICIENT_DATA` when stationary/uncertain), with actual GPS speed vs labeled planning estimate.
- **Advisory Engine & Multi-Ambulance Conflict Resolution:** Emits explainable states (`NORMAL`, `APPROACHING`, `PREPARE`, `HOLD`, `BLOCKED`, `INSUFFICIENT_DATA`, `PASSED`, `RECOVERING`), enforces safety gates (stale GPS, missing camera, invalid prediction, downstream `>= 80%` blocked), resolves cross-approach conflicts by priority/starvation/ETA, and automatically withdraws advisories on completion/cancellation/passing.
- **Persistent Deduplicated Advisory History (`backend/services/advisory_history_store.py`):** Logs state transitions with provenance and model version to `data/ai_advisory_history.jsonl` and exposes `/api/v1/officers/advisories` and `/api/v1/officers/advisories/history`.
- **Officer Dashboard Integration (`city-map.js`, `map.manager.js`, `junctions.js`, `analytics.js`, `officer.js`):** Connected active-mission-only junction advisory markers on City Map, AI Priority Assessment on Junction Control, and live AI Decision History on AI Analytics.

### Phase G — Complete System Verification, Bug Fixing & Performance Optimization
- **Corridor & CV Bug Fixes (`corridor_advisory_service.py`, `camera_vision_service.py`):** Tightened Stage 2 cross-track matching from `250 m` to `65 m`, added `80 m` off-route and `> 75°` opposite-heading checks, added Stage 1 arterial road-bearing connectivity checks, and added `15 s` camera frame staleness detection (`STALE`).
- **Officer UI Parity Fixes (`overview.js`, `fleet.js`):** Replaced hardcoded `Overview` junction/camera placeholders with live backend advisory/camera state and aligned `Fleet` GPS source labels (`Vehicle GPS (Simulated)`).
- **All-Video & Performance Benchmark:** Verified all 7 `.mp4` videos (`172–203 ms` warm YOLO11n CPU inference), `7.36 ms` mean 4-device telemetry API latency, `7.81 ms` WebSocket latency, and `514.1 MB` RSS.
- **Verification Report & Regression Suite:** Added `tests/test_phase_g_verification.py` and `docs/PHASE_G_VERIFICATION_REPORT.md`.

### Phase H — Hospital Application Integration & Mobile Driver PWA
- **Hospital Portal (`/hospital`, `backend/api/hospitals_app.py`, `backend/services/hospital_state_service.py`):** Separate login with hospital validation (`Hospital Name (Area)` dropdown standardized to the 10 active Bengaluru hospitals matching City Map pins), Overview, Incoming Ambulances, Mission History, Availability (`Not reported` default), Settings, and real-time WebSocket sync.
- **Incremental Migrations (`006_hospital_staff_and_sync.sql`, `007_deactivate_two_hospitals.sql`):** Non-destructive SQL adding `HOSPITAL_STAFF`, `hospital_staff_assignments`, `hospital_availability`, acknowledgment/handover columns on `missions`, RLS policies, and deactivating `HOSP-BLR-09` & `HOSP-BLR-11` (`is_active = FALSE`) while preserving historical data.
- **Three-Way Synchronization:** Driver ↔ Officer ↔ Committed Destination Hospital WebSocket sync, destination-change withdrawal, distinct physical arrival vs handover confirmation, and immediate route cleanup on arrival.
- **Officer Integration:** Added `Hospitals` tab (`frontend/officer/pages/hospitals.js`) and `Open Hospital App` shortcut.
- **Mobile Driver PWA (`frontend/driver/manifest.webmanifest`, `frontend/driver/sw.js`, `driver.css`, `driver.js`, `mission.js`):** 320px–430px responsive layout, modal z-index isolation, standalone manifest, static-only service worker, and compact hospital acknowledgment status.

### Phase I & I.1 — Intelligent Traffic Signal Simulation & Adaptive Optimization
- **Simulated Signal Controller (`backend/services/signal_simulation_service.py`):** Implemented `NORMAL -> PREPARING -> YELLOW -> ALL_RED -> EMERGENCY_GREEN -> RECOVERY -> YELLOW -> ALL_RED -> NORMAL` safety state machine with `MAX_EMERGENCY_GREEN_SEC = 32.0` anti-starvation cap, axis-aware `compute_adaptive_lead_time_sec`, and `0` conflicting greens.
- **5-Way Multi-Seed SUMO TraCI Benchmark (`ml/benchmark_sumo_signals.py`, `docs/PHASE_I_1_OPTIMIZATION_REPORT.md`):** Evaluated 8 scenarios × 2 seeds (`80` runs total, `14/16` completed per strategy): `adaptive_lgbm` reduced median cross-traffic delay from `13.45 s` (`predictive_lgbm`) to `9.75 s` while keeping average ambulance journey time (`55.29 s`) near `predictive_lgbm` (`54.14 s`) vs `fixed_time` (`63.14 s`), with `0` safety violations across all 80 runs; `downstream_blocked` (`2/16` per strategy) remained `INCOMPLETE` due to physical exit-edge saturation.
- **Officer & Driver Integration (`junctions.js`, `analytics.js`, `mission.js`, `driver.js`, `officers.py`, `missions.py`):** Added simulated signal phase/countdown/priority state to Junction Control, 5-strategy SUMO benchmark table (including `Avg Cross-Traffic Delay (s)`) to AI Analytics, and compact next-junction advisory to Driver App (`/api/v1/missions/advisory/me`).

### Phase J — Complete System Integration, Security, Reliability & Dynamic Priority
- **Dynamic Emergency Priority Modification (`009_mission_priority_updates.sql`, `missions.py`, `mission_service.py`, `driver.js`, `mission.js`, `officer.js`, `hospital.js`):** Added `PATCH /api/v1/missions/{id}/priority`, `MISSION_PRIORITY_UPDATED` three-way WebSocket sync, Driver confirmation modal, `mission_priority_history` audit trail, and Officer/Hospital history display.
- **Stage 1 GPS Heading Bug Fix (`corridor_advisory_service.py`):** Fixed `detect_upcoming_junctions_for_mission()` to fall back from `heading_deg` to `GpsTelemetryOut.heading`, enabling live Stage 1 heading-cone detection and multi-ambulance conflict arbitration.
- **Phase J Audits:** Completed security/RLS audit (`docs/SECURITY_AUDIT.md`), Ryzen AI 7 performance benchmark (`docs/PERFORMANCE_REPORT.md`), integration report (`docs/PHASE_J_INTEGRATION_REPORT.md`), and E2E test report (`docs/END_TO_END_TEST_REPORT.md`).

### Phase L — Final Verification, Demonstration & Release
- **Remote HTTPS/WSS & Hospital Audio Alerts (`hospital.js`, `hospital/index.html`, `api.interface.js`):** Verified zero hardcoded `localhost`/`ws://` URLs in frontend runtime code; added muteable Web Audio chime for new incoming ambulances and priority escalations.
- **Repeatable Demo & Release Packaging (`scripts/run_hackathon_demo.py`, `docs/INSTALLATION_GUIDE.md`, `docs/HACKATHON_DEMO_GUIDE.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/FINAL_VERIFICATION_REPORT.md`):** Created repeatable env-driven demo script and clean release ZIP excluding `.env`, caches, virtualenvs, and non-redistributable Getty preview clips.

### Frontend Design Updates (Officer Dashboard)
- **Junction Control Redesign:** Direction-wise traffic monitoring (North/South/East/West approaches), AI Priority Assessment card, and traffic density comparison layout (illustrative preview data).
- **AI Analytics Redesign:** Focused layout with Queue Clearance Prediction, Model Evaluation (Baseline vs LightGBM), Mission Performance, AI Decision Summary, and AI Decision History (illustrative preview data).

---

## 2. Partially Implemented / Preview-Only
- **Officer Fleet Detail Panel (`frontend/officer/pages/fleet.js`):** Core GPS source is displayed; `(Simulated)` badge parity with `city-map.js` and `driver.js` can be added if needed.
- **AI Decision History (`frontend/officer/pages/analytics.js`):** Awaits Phase F (Predictive Corridor Preparation and Advisory Logic).

---

## 3. Pending Work (Next Phases)
- **Real-World Calibration (Future):** Collect independently measured Bengaluru field queue-clearance labels if real-world validation is desired (`real_world_labels_available` is currently `false`).
- **Live Browser & Hardware QA:** End-to-end manual verification against live Supabase Auth, OSRM, WebSockets, multi-ambulance virtual GPS runs, camera detection, and Officer/Driver UIs.

---

## 4. Unverified in This Environment
- **Physical ESP32 + NEO-6M Hardware:** Not tested (no physical hardware or `arduino-cli` available; firmware preserved untested).
- **Live Browser E2E Automation:** Playwright is not installed; frontend `.js` files are syntax-checked via `node --check`.
- **Live Supabase Auth Round-Trip:** Automated `pytest` suites use deterministic test token resolvers; live Supabase login/RLS should be verified against the configured `.env` project during manual QA.
