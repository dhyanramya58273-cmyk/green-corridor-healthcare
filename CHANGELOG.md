# Changelog

## Unreleased — Phase M.1 Independent Review Corrections
- Completed `requirements.txt` with all runtime, ML/vision (`numpy`, `pandas`, `joblib`, `scikit-learn`, `lightgbm`, `opencv-python-headless`, `ultralytics`, `lap`, `matplotlib`), and testing (`pytest`, `anyio`) dependencies.
- Replaced hardcoded `camera_service: "unavailable"` in `backend/api/health.py` with live non-blocking `CameraVisionService.get_health_summary()`.
- Hardened `backend/services/routing_service.py` (`_parse_geojson_coordinates`) to validate every 2D/3D GeoJSON coordinate independently and reject malformed/non-finite geometry without straight-line fallback.
- Hardened `backend/core/security.py` (`get_client_ip`) to honor `CF-Connecting-IP` / `X-Forwarded-For` only from explicitly configured `TRUSTED_PROXY_IPS`, and updated `run_server.py` to enforce `workers=1` and `proxy_headers=False`.
- Added `Dockerfile` and `.dockerignore` for reproducible CPU container deployment.
- Aligned `MODEL_CARD.md` (`1.074s` training duration) and `README.md` (`3.056 s` / `4.768 s` / `0.5464` mathematical baseline metrics) with `ml/artifacts/evaluation_report.json` and `model_metadata.json`.
- Made `tests/test_phase_h_hospital_and_pwa.py` 100% offline-capable without `.env` and added `tests/test_phase_m1_review_fixes.py`.

## Unreleased — Public GitHub Preparation (Phase M)
- Added `.github/workflows/ci.yml` for automated Python syntax, JS syntax, secret-file guard, and core `pytest` checks.
- Updated `.gitignore` to exclude `.env`, secrets, caches, virtualenvs, release ZIPs, and oversized/non-redistributable video files.
- Added `THIRD_PARTY_NOTICES.md`, `SECURITY.md`, `CONTRIBUTING.md`, and `GITHUB_RELEASE_CHECKLIST.md`.
- Rewrote `README.md` with full architecture diagram, setup steps, and verified simulation metrics.

## Phase L — Final Verification, Demonstration & Release
- Added muteable Web Audio alert chime in Hospital Portal for new incoming ambulances and priority escalations.
- Added `scripts/run_hackathon_demo.py` repeatable demo runner.
- Fixed Hospital login `/api/v1/hospitals` unauthenticated `401` and Driver PWA `manifest.webmanifest` scope warning.

## Phase J — System Integration, Security Audit & Dynamic Priority
- Added `PATCH /api/v1/missions/{mission_id}/priority`, `009_mission_priority_updates.sql`, `mission_priority_history`, and `MISSION_PRIORITY_UPDATED` three-way WebSocket sync.
- Fixed Stage 1 GPS heading field fallback (`heading_deg` -> `heading`) in `corridor_advisory_service.py`.

## Phase I & I.1 — Intelligent Traffic Signal Simulation & Adaptive Optimization
- Implemented `SignalStateMachine` (`YELLOW` + `ALL_RED` + `MAX_EMERGENCY_GREEN_SEC = 32.0`) and `compute_adaptive_lead_time_sec`.
- Ran 80-run 5-strategy SUMO TraCI benchmark (`adaptive_lgbm` reduced median cross-traffic delay from `13.45 s` to `9.75 s` with `0` safety violations).

## Phase H — Hospital Portal & Mobile Driver PWA
- Added `/hospital` portal, `006_hospital_staff_and_sync.sql`, `007_deactivate_two_hospitals.sql`, `008_provision_hospital_staff.sql`, standardized 10 active Bengaluru hospitals, and Driver PWA shell.

## Phase A–G — Core Platform, Virtual GPS, YOLO Vision & LightGBM Advisory
- Built FastAPI + Supabase RLS two-stage mission coordinator, OSRM road routing, HMAC v2 virtual GPS, `yolo11n.pt` + ByteTrack camera workers, SUMO-trained LightGBM queue clearance model, and corridor advisory engine.
