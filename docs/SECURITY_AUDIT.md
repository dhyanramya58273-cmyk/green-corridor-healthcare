# Phase J — Security & Secret Management Audit

**Project:** Green Corridor (Healthcare) — Bengaluru  
**Audit Date:** 2026-12-06

---

## 1. Secret Management & Static Exposure
- **Root `.env` & `.env.example`:** Server-side secrets (`SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, `GPS_DEVICE_SECRETS`) are loaded only in `backend/core/config.py` from `.env`. `.env.example` contains empty placeholders only.
- **Hardcoded Secret Scan:** Scanned `backend/**/*.py` for hardcoded service-role keys, private keys, or credentials — `0` hardcoded secrets found.
- **Static File Isolation (`backend/main.py`, verified by `test_static_secret_files_not_exposed` & `test_public_config_hides_private_keys`):** `.env`, `backend/`, `tests/`, `docs/`, `ml/`, and `hardware/secrets.h.example` are not mounted or served statically; `/api/v1/auth/public-config` exposes only public `supabase_url` and `supabase_anon_key`.
- **Frontend Console Hygiene:** Scanned `frontend/**/*.js` (non-vendor) for `console.log` — `0` occurrences found.

---

## 2. Authentication, RBAC & RLS Audit
- **Migrations Audited:** `001_initial_schema.sql` through `009_mission_priority_updates.sql`.
- **RLS & `SECURITY DEFINER` Helpers:**
  - All `private.*` helpers (`is_active_driver()`, `is_active_officer()`, `current_user_org()`, `current_user_hospital_id()`, `is_driver_assigned_to_ambulance()`) use `SECURITY DEFINER` with `SET search_path = ''` and `REVOKE ALL ... FROM PUBLIC, anon`.
  - `004_fix_rls_and_home_hospital.sql` revokes blanket table privileges and grants narrow column-level `UPDATE` on `public.missions` (excluding `emergency_priority`, `driver_id`, `ambulance_id`, `organization_id`, `mission_code`, `started_at`).
  - `006_hospital_staff_and_sync.sql` isolates `HOSPITAL_STAFF` via `private.current_user_hospital_id()` and restricts `missions` reads/ack updates to `TRANSPORTING_PATIENT`+ rows matching their assigned hospital.
  - `009_mission_priority_updates.sql` preserves column-level `UPDATE` protection on `emergency_priority` by introducing `public.update_active_mission_priority(...)` (`SECURITY DEFINER`, `SET search_path = ''`), which atomically checks `private.is_active_driver()`, mission ownership, active stage, and `P1`/`P2`/`P3` validity before updating `missions` and writing an immutable row to `public.mission_priority_history`.
- **Automated RBAC & Negative Verification (`pytest`):**
  - Cross-driver priority updates rejected (`403`), Officer/Hospital priority updates rejected (`403`), completed/cancelled mission priority updates rejected (`409`), invalid priorities rejected (`422`), expired/invalid tokens rejected (`401`), WebSocket query-string tokens rejected, and DB write failure (`503`) blocks in-memory state and WS broadcast.

---

## 3. Environment Gaps & Manual QA Required
- **Live Supabase Credential Round-Trip:** Automated `pytest` suites use deterministic test token resolvers (`security.set_test_token_resolver`). Executing `009_mission_priority_updates.sql` in the Supabase SQL Editor and verifying all 15 live accounts (`4` drivers, `1` officer, `10` hospital staff) against the live Supabase Auth/PostgREST instance remains a manual/deployment verification step.
