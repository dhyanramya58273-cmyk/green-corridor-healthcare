# Green Corridor (Healthcare) — Phase 2 Architecture

**Team:** Shadow Stack • **Domain:** Healthcare (Ambulance Only) • **City:** Bengaluru

## 1. Backend (`backend/`)
- **FastAPI (`backend/main.py`):** Serves `/` (Officer), `/driver` (Driver), `/shared` (assets), `/api/v1/*`, and `/ws`. Never exposes `.env`, `backend/`, `tests/`, or `docs/`.
- **Supabase Auth & Pooled Client (`backend/services/supabase_service.py`, `backend/core/security.py`):** Per-event-loop pooled `httpx.AsyncClient` with sanitized `[auth_timing]` logs. Derives identity strictly from verified JWTs and queries `profiles`, `ambulance_assignments`, and `ambulances` directly using user-scoped RLS tokens.
- **OSRM Road Routing (`backend/services/routing_service.py`):** Uses primary `router.project-osrm.org` with automatic fallback to `routing.openstreetmap.de/routed-car`, bounded timeouts, 30s cache, and zero straight-line fallback.
- **Authoritative ETA (`backend/services/eta_service.py`):** Uses smoothed recent reliable GPS speed when moving, retains recent moving speed at temporary stops, and uses `35 km/h` planning speed when stationary/GPS-unavailable (keeping actual speed `0 km/h` or `Speed unavailable`).
- **Mission Coordinator (`backend/services/mission_service.py`):** Per-ambulance async locks, strict DB persistence before WebSocket broadcast, and Supabase restoration on refresh/restart.
- **WebSocket Isolation (`backend/websocket/connection_manager.py`):** First-message `AUTH` (no query-string tokens), keying driver sockets by `(driver_id, ambulance_id)` and officer sockets by `organization_id`.

## 2. Database (`backend/migrations/`)
- `001`–`004`: 9 PostgreSQL tables with RLS enabled on all tables, `private.*` `SECURITY DEFINER` helpers (`SET search_path = ''`), operation-specific policies, and column-level `UPDATE` restrictions on `public.missions`.

## 3. Phase C–F Extensions (Virtual GPS, Camera Vision, AI Queue Clearance & Predictive Advisories)
- **Virtual GPS (`scripts/dev_gps_device_client.py`):** OSRM road-following virtual tracker (`is_simulated=true`, HMAC-SHA256 v2).
- **Camera Vision (`backend/services/camera_vision_service.py`):** Shared per-video `yolo11n.pt` + ByteTrack worker threads (`RECORDED_DEMO_FOOTAGE`, `is_live_cctv: false`).
- **AI Queue Clearance (`backend/services/queue_clearance_service.py`):** SUMO-trained LightGBM + validation-calibrated conformal quantile intervals (`lgbm-queue-blr-v1.0.0`).
- **Predictive Corridor Advisory Engine (`backend/services/corridor_advisory_service.py`, `backend/services/advisory_history_store.py`):**
  - Stage 2 OSRM route projection & Stage 1 heading-cone detection for upcoming Bengaluru junctions.
  - Explainable advisory states (`NORMAL`, `APPROACHING`, `PREPARE`, `HOLD`, `BLOCKED`, `INSUFFICIENT_DATA`, `PASSED`, `RECOVERING`) with multi-ambulance conflict resolution and starvation guard.
  - Persistent deduplicated advisory history (`data/ai_advisory_history.jsonl`). All outputs are advisory/simulation only; physical municipal signals are not connected.

## 4. Phase H Extensions (Hospital Portal, 3-Way Sync & Mobile Driver PWA)
- **Hospital RBAC & RLS (`backend/migrations/006_hospital_staff_and_sync.sql`, `backend/api/hospitals_app.py`):** `HOSPITAL_STAFF` role isolated by `assigned_hospital_id` via `private.current_user_hospital_id()`, FastAPI `require_hospital_staff`, and `hospital_id`-keyed WebSocket rooms.
- **Three-Way Sync (`backend/services/mission_service.py`, `backend/websocket/connection_manager.py`):** Notifies committed destination hospitals only during `TRANSPORTING_PATIENT`, withdraws on destination change/cancel/complete, clears routes immediately on physical arrival, and tracks acknowledgment + patient handover separately.
- **Mobile Driver PWA (`frontend/driver/manifest.webmanifest`, `frontend/driver/sw.js`):** Standalone installable shell caching only static `/driver/` and `/shared/` assets.

## 5. Phase I & I.1 Extensions (Simulated Signal Controller & Adaptive Benchmark)
- **Simulated Signal Controller (`backend/services/signal_simulation_service.py`):** Enforces safe `YELLOW` (`3.0 s`) + `ALL_RED` (`2.0 s`) transitions, safe opposing-axis recovery (`RECOVERY -> YELLOW -> ALL_RED -> NORMAL`), `MAX_EMERGENCY_GREEN_SEC = 32.0 s` anti-starvation cap, axis-aware adaptive lead timing (`compute_adaptive_lead_time_sec`), and spillback/GPS-loss withdrawal; integrated into `corridor_advisory_service`, Officer Junction Control, and Driver `/api/v1/missions/advisory/me`.
- **SUMO TraCI Benchmark (`ml/benchmark_sumo_signals.py`):** Evaluates Fixed Time, Reactive, Predictive Math, Predictive LightGBM, and Adaptive LightGBM across 8 scenarios × 2 seeds (`80` runs) under identical seeds and demand; outputs `phase_i_benchmark_report.json` to AI Analytics.

## 6. Phase J Extensions (Dynamic Priority Modification & Audit)
- **Narrowly Scoped Priority RPC (`backend/migrations/009_mission_priority_updates.sql`):** `public.update_active_mission_priority(...)` (`SECURITY DEFINER`, `SET search_path = ''`) preserves column-level `UPDATE` restrictions on `public.missions.emergency_priority` while atomically logging changes to `public.mission_priority_history` and `public.mission_events`.
- **Three-Way `MISSION_PRIORITY_UPDATED` Sync (`backend/api/missions.py`, `backend/websocket/connection_manager.py`):** Updates Driver, Officer, and committed destination Hospital (Stage 2 only) in-place and triggers advisory/conflict re-evaluation without interrupting GPS or signal safety transitions.
