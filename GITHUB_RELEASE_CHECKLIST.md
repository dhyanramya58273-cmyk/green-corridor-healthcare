# GitHub Public Release Checklist — Green Corridor (Team Shadow Stack)

**Repository:** `green-corridor-healthcare`  
**Default Branch:** `main`  
**Visibility:** Public  
**Date:** 2026-12-06

---

## 1. Verification Status Summary

| Category | Status | Details |
| --- | --- | --- |
| **Secret & Credential Scan** | **PASS** | Scanned `backend/`, `frontend/`, `scripts/`, `tests/`, `backend/migrations/`, and docs. Zero hardcoded Supabase keys, DB passwords, JWTs, or HMAC secrets found. `.env` and `hardware/secrets.h` are gitignored and untracked. |
| **Git History Security** | **PASS** | Fresh repository initialized on `main` (`Initial public release: Green Corridor - Shadow Stack`); zero historical secret leaks. |
| **File-Size Analysis (< 100 MiB Limit)** | **PASS** | All `videos/*.mp4` (`700.27 MB` total) and `*.zip` archives excluded via `.gitignore`. Largest tracked file is `yolo11n.pt` (`5.35 MB`), well below GitHub's `100 MiB` limit. |
| **Third-Party Licensing & Copyright** | **PASS (Pending Team License Approval)** | Excluded `gettyimages-*` clips and oversized videos. Created `THIRD_PARTY_NOTICES.md`. Recommended `AGPL-3.0` (due to Ultralytics `yolo11n.pt`) or `MIT` if Ultralytics is decoupled; no `LICENSE` file applied yet pending team sign-off. |
| **Backend & Integration Tests (`pytest`)** | **PASS** | `python -m pytest tests/ -v`: `57 passed` (`8` LightGBM deprecation warnings) in local environment. Note: uses deterministic test token resolvers for Supabase Auth isolation tests. |
| **Frontend JS Syntax (`node --check`)** | **PASS** | `25` non-vendor `.js` files checked under `frontend/`, `0` failures. |
| **GitHub Actions CI (`.github/workflows/ci.yml`)** | **PASS (Static Config Validated)** | Covers secret-file guard, `compileall`, `node --check`, and core `pytest` without requiring `.env` or local `.mp4` videos. Will execute live upon push to GitHub. |
| **Live Browser E2E (Playwright / Chrome DevTools)** | **NOT VERIFIED** | Playwright is not installed and Chrome remote debugging (`DevToolsActivePort`) was inactive in this environment. |
| **Live Supabase 15-Account Integration** | **NOT VERIFIED (Automated)** | Automated suite uses mocked token resolvers; user manually confirmed 3-way sync, migration `009`, dynamic priority, and Cloudflare Tunnel. |
| **Physical ESP32 + NEO-6M Hardware** | **NOT VERIFIED** | Verified via HMAC v2 virtual GPS simulator (`scripts/dev_gps_device_client.py`) and unit tests only. |

---

## 2. Included vs Excluded Files
- **Included:** `backend/` (including `migrations/001`–`009`), `frontend/` (Driver PWA, Officer Dashboard, Hospital Portal, shared assets), `ml/` (SUMO configs, `sumo_queue_clearance.csv`, trained LightGBM artifacts, 80-run benchmark artifacts), `yolo11n.pt`, `scripts/`, `tests/`, `docs/`, `hardware/esp32_emergency_gps_tracker.ino`, `hardware/secrets.h.example`, `.env.example`, `requirements.txt`, `run_server.py`, `.github/workflows/ci.yml`, `README.md`, `PROJECT_PROGRESS.md`, `MODEL_CARD.md`, `DATASET_CARD.md`, `THIRD_PARTY_NOTICES.md`, `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`.
- **Excluded (via `.gitignore`):** `.env`, `.env.*` (except `.env.example`), `hardware/secrets.h`, `*.pem`/`*.key`, `v/`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `node_modules/`, `data/*.jsonl`, `*.zip`, `videos/*.mp4` (including `gettyimages-*` and 4K originals).

---

## 3. Remaining Limitations & Public Release Readiness
- **Simulation-Only Signals:** `real_world_signals_connected: false`; `real_world_labels_available: false`; `is_live_cctv: false`.
- **License File:** Team Shadow Stack should review `THIRD_PARTY_NOTICES.md` and approve `AGPL-3.0` (or commercial/decoupled `MIT`) before adding `LICENSE` and pushing publicly.
- **Public Push Status:** Local repository is staged, verified, and committed on `main`. Remote creation and `git push` are intentionally held pending user approval.
