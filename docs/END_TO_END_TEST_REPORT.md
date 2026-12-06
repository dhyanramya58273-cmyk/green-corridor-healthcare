# Phase J — End-to-End Test & Verification Report

**Project:** Green Corridor (Healthcare) — Bengaluru  
**Date:** 2026-12-06

---

## 1. Automated Verification Executed (After Final Edits)
- **Python Test Suite (`python -m pytest tests/ -v`):**
  - Covers `test_phase2_backend.py`, `test_phase3_1_navigation.py`, `test_phase3_gps_devices.py`, `test_phase_c_virtual_gps.py`, `test_phase_d_camera_vision.py`, `test_phase_e_ai_queue_model.py`, `test_phase_f_corridor_advisory.py`, `test_phase_g_verification.py`, `test_phase_h_hospital_and_pwa.py`, `test_phase_i_signal_simulation.py`, and `test_phase_j_priority_and_audit.py`.
  - Includes negative cases: invalid/expired tokens, cross-driver/cross-hospital isolation, invalid priorities, completed/cancelled mission mutations, DB write failures, stale/duplicate/out-of-order GPS, invalid HMAC signatures, missing/corrupt videos, and downstream gridlock (`BLOCKED`).
- **Frontend JavaScript Syntax (`node --check`):**
  - `25` non-vendor `.js` files under `frontend/` checked with `0` syntax failures.
- **SUMO TraCI Benchmark (`python ml/benchmark_sumo_signals.py`):**
  - `80` simulation runs (`5` strategies × `8` scenarios × `2` seeds), `0` safety violations across all `80` runs (`14/16` completed per strategy; `2/16` `downstream_blocked` incomplete due to physical exit-edge saturation).

---

## 2. Environment Gaps / Unverified in This Session
- **Live Chrome DevTools / Playwright Browser E2E:** Playwright is not installed (`playwright: False`), and `chrome_devtools` MCP could not attach (`ENOENT` on `DevToolsActivePort` because Chrome remote debugging was not active). Live viewport checks (`320px`/`360px`/`390px`/`430px`) and PWA install prompts require opening Chrome with remote debugging enabled or running manual browser QA.
- **Live Supabase Account Round-Trip (15 Accounts):** Automated tests use deterministic test token resolvers; live login/RLS across all `4` driver, `1` officer, and `10` hospital staff accounts should be verified after applying `009_mission_priority_updates.sql` in Supabase.
- **Physical ESP32 + NEO-6M Hardware:** Not tested in this environment (virtual HMAC v2 GPS client and unit tests used instead).
