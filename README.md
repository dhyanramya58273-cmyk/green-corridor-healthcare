# Green Corridor — AI-Powered Ambulance Coordination

**Team:** Shadow Stack  
**Domain:** Healthcare Emergency Response & Simulated Traffic Corridor Coordination (Bengaluru)  
**Scope Notice:** All traffic signal phases, queue predictions, and SUMO benchmarks are **software simulation and advisory outputs only** (`real_world_signals_connected: false`, `is_live_cctv: false`). No physical municipal traffic signals or live CCTV feeds are controlled.

---

## Overview

Green Corridor is a three-portal emergency coordination platform connecting **Ambulance Drivers** (`/driver`), **Traffic Officers** (`/`), and **Hospital Emergency Reception Staff** (`/hospital`) over authenticated REST APIs, real-time WebSockets, OpenStreetMap/OSRM road routing, YOLO11n vehicle detection, LightGBM queue-clearance prediction, and an Eclipse SUMO + TraCI simulated signal controller.

---

## Problem Statement

Emergency ambulances in dense urban intersections experience unpredictable delays at signalized junctions and uncoordinated hospital handoffs. Conventional pre-hospital workflows often lack:
1. Destination-free emergency dispatch before patient pickup.
2. Dynamic emergency priority escalation or de-escalation without cancelling active missions.
3. Predictive junction queue-clearance estimation that balances ambulance travel time against cross-traffic delay.
4. Real-time three-way synchronization between the ambulance crew, traffic command, and the receiving hospital.

---

## Key Features

- **Two-Stage Ambulance Emergency Response:** Separates Stage 1 (`RESPONDING_TO_EMERGENCY` / `AT_EMERGENCY_LOCATION`) from Stage 2 (`TRANSPORTING_PATIENT` / `COMPLETED`).
- **Destination-Free Emergency Response:** Drivers can activate Stage 1 immediately without pre-selecting a hospital; hospitals are notified only after Stage 2 destination commitment.
- **Dynamic Emergency Priority Modification:** Active drivers can escalate or de-escalate `P1` / `P2` / `P3` with confirmation (`PATCH /api/v1/missions/{id}/priority`), preserving mission ID, route, and hospital acknowledgment while recording an immutable audit trail (`mission_priority_history`).
- **Smartphone and Virtual Vehicle GPS:** Supports browser Geolocation API fallback and HMAC-SHA256 v2 authenticated dedicated/virtual vehicle GPS (`scripts/dev_gps_device_client.py`) with stale, duplicate, and out-of-order rejection.
- **Road-Following Navigation and ETA:** OSRM road-only routing (`router.project-osrm.org` with `routing.openstreetmap.de` fallback), progressive route shortening, turn-by-turn steps, voice guidance, and `35 km/h` stationary planning ETA (zero straight-line fallback).
- **YOLO-Based Vehicle Detection:** Shared per-video `yolo11n.pt` + ByteTrack worker threads computing direction-wise vehicle counts and stopped queue estimates from recorded traffic footage.
- **LightGBM Queue Clearance Prediction:** SUMO-trained LightGBM + validation-calibrated conformal prediction intervals (`lgbm-queue-blr-v1.0.0`).
- **Adaptive Signal Preemption Simulation:** `SignalStateMachine` enforcing `YELLOW` (`3.0 s`), `ALL_RED` (`2.0 s`), `MAX_EMERGENCY_GREEN_SEC` (`32.0 s`), downstream spillback protection, and safe opposing-axis recovery.
- **Multiple Ambulance Conflict Management:** Priority- and ETA-based arbitration with anti-starvation hold limits across simultaneous active ambulances.
- **Driver, Officer, and Hospital Synchronization:** Isolated WebSocket rooms (`MISSION_STARTED`, `LOCATION_UPDATED`, `MISSION_STAGE_UPDATED`, `MISSION_PRIORITY_UPDATED`, `ROUTE_UPDATED`, `HOSPITAL_INCOMING_UPDATED`, `HOSPITAL_ACK_UPDATED`, `HOSPITAL_HANDOVER_CONFIRMED`, `MISSION_COMPLETED`, `MISSION_CANCELLED`).
- **Hospital Notification and Acknowledgment:** Target-hospital-only incoming queue, destination-change withdrawal, and muteable Web Audio alert chime for new arrivals and priority escalations.
- **Patient Handover Confirmation:** Distinct physical arrival (`COMPLETED`) vs hospital staff patient handover confirmation.
- **Supabase Authentication and Data Isolation:** JWT verification, strict role checks (`DRIVER`, `OFFICER`, `HOSPITAL_STAFF`), permanent ambulance/hospital assignments, and PostgreSQL Row Level Security (RLS).

---

## System Architecture

```mermaid
flowchart LR
    DRV["Driver PWA (/driver)"] <-->|"REST + WSS"| API["FastAPI Backend"]
    OFF["Officer Dashboard (/)"] <-->|"REST + WSS"| API
    HSP["Hospital Portal (/hospital)"] <-->|"REST + WSS"| API
    VGPS["Virtual / Device GPS (HMAC v2)"] -->|"POST /telemetry/device"| API

    API <-->|"JWT + RLS + RPC"| SUPA["Supabase Auth & PostgreSQL"]
    API -->|"Road Routes"| OSRM["OSRM Routing"]
    API -->|"Recorded Video"| YOLO["YOLO11n + ByteTrack"]
    YOLO -->|"Queue Counts"| LGBM["LightGBM + Conformal"]
    LGBM -->|"Clearance + Uncertainty"| ADV["Corridor Advisory & SignalStateMachine"]
    SUMO["Eclipse SUMO + TraCI Benchmark"] -.->|"Benchmark Artifacts"| API
```

---

## Complete System Workflow

1. **Authentication:** Driver, Officer, and Hospital Staff authenticate via `/api/v1/auth/login` against Supabase Auth and PostgreSQL RLS profiles.
2. **Stage 1 Dispatch:** Driver selects priority (`P1`/`P2`/`P3`) and activates an emergency without a hospital destination; Officer sees the live unit immediately while hospitals remain unnotified.
3. **Corridor Advisory & Signal Simulation:** Backend projects GPS/heading onto upcoming Bengaluru junctions, reads YOLO11n queue counts, predicts queue clearance with LightGBM, resolves multi-ambulance conflicts, and steps the simulated signal controller.
4. **Dynamic Priority Change (Optional):** Medical crew updates priority in-place; Supabase RPC `update_active_mission_priority` persists the audit entry before `MISSION_PRIORITY_UPDATED` syncs all authorized portals and recalculates conflicts.
5. **Stage 2 Transport & Hospital Sync:** Driver marks scene arrival, selects one of the 10 active Bengaluru hospitals, and starts transport. Only the selected hospital receives the incoming alert and acknowledges readiness.
6. **Arrival & Handover:** Driver confirms hospital arrival (routes clear across maps), Hospital confirms patient handover, and full timeline + priority audit history remain available.

---

## Technology Stack

- **Backend:** Python 3.12+, FastAPI, Starlette, Pydantic v2, Uvicorn, httpx
- **Database & Auth:** Supabase (PostgreSQL, GoTrue Auth, PostgREST, Row Level Security)
- **Frontend:** Vanilla ES Modules, HTML5, CSS3, Leaflet, OpenStreetMap tiles, Web Audio API, PWA Service Worker
- **Routing:** OSRM (`router.project-osrm.org`, `routing.openstreetmap.de`)
- **Computer Vision & ML:** Ultralytics `yolo11n.pt`, ByteTrack, OpenCV, LightGBM, scikit-learn
- **Simulation & Testing:** Eclipse SUMO + TraCI, pytest, Node.js (`node --check`)

---

## Repository Structure

```text
green_corridor_healthcare/
├── .github/workflows/ci.yml      # GitHub Actions CI workflow
├── backend/
│   ├── api/                      # Auth, missions, officers, hospital, telemetry, routing, cameras
│   ├── core/                     # Config, security, rate limiting, exceptions
│   ├── migrations/               # Incremental Supabase SQL migrations (001..009)
│   ├── models/                   # Enums and Pydantic schemas
│   ├── services/                 # Mission, GPS, ETA, OSRM, YOLO, LightGBM, advisory, signal sim
│   └── websocket/                # Role- and hospital-isolated WebSocket manager
├── docs/                         # Architecture, guides, audits, and phase reports
├── frontend/
│   ├── driver/                   # Mobile Driver PWA (/driver)
│   ├── hospital/                 # Hospital Emergency Reception Portal (/hospital)
│   ├── officer/                  # Traffic Officer Command Dashboard (/)
│   └── shared/                   # Shared API client, map manager, hospital directory, styles
├── hardware/                     # ESP32 + NEO-6M sketch and secrets.h.example
├── ml/                           # SUMO dataset generator, LightGBM trainer, TraCI benchmark, artifacts
├── scripts/                      # Virtual GPS simulator and repeatable hackathon demo script
├── tests/                        # Automated pytest suite (57 tests)
├── videos/                       # Local traffic video drop folder (.mp4 excluded from Git)
├── .env.example                  # Safe environment variable template
├── requirements.txt              # Python dependencies
└── run_server.py                 # FastAPI Uvicorn entry point
```

---

## Installation Instructions

1. **Clone the repository:**
   ```bash
   git clone https://github.com/<your-org>/green-corridor-healthcare.git
   cd green-corridor-healthcare
   ```
2. **Create a Python virtual environment and install dependencies:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install --upgrade pip
   pip install -r requirements.txt
   ```
3. **Traffic Video Setup (Optional for Camera Worker Demo):**
   - Local `.mp4` traffic clips are excluded from Git due to file size and third-party media restrictions.
   - To test camera detection locally, place any road-traffic `.mp4` clips inside `videos/`. Without videos, the backend starts cleanly and marks camera feeds as unavailable (`INSUFFICIENT_DATA`).
4. **Eclipse SUMO (Optional for Re-running Benchmarks):**
   - Install Eclipse SUMO 1.28.0+ and ensure `sumo` is on `PATH` only if re-running `ml/generate_sumo_dataset.py` or `ml/benchmark_sumo_signals.py`. Pre-computed benchmark artifacts are already included in `ml/artifacts/`.

See [docs/INSTALLATION_GUIDE.md](docs/INSTALLATION_GUIDE.md) for full Windows setup steps.

---

## Environment Variable Configuration

Copy `.env.example` to `.env` (never commit `.env`):
```powershell
Copy-Item .env.example .env
```
Developers must supply their **own** Supabase project URL, keys, and device HMAC secrets:
- `SUPABASE_URL`: Your Supabase project URL
- `SUPABASE_ANON_KEY`: Your Supabase anon/public key
- `SUPABASE_SERVICE_ROLE_KEY`: Server-side only (optional admin operations; never exposed to browser)
- `DATABASE_URL`: PostgreSQL connection string (optional)
- `ALLOWED_ORIGINS`: Comma-separated allowed origins (e.g., `http://127.0.0.1:8000`)
- `TRUSTED_PROXY_IPS`: Comma-separated trusted proxy IPs for forwarding headers (default `127.0.0.1,::1`)
- `GPS_DEVICE_SECRETS`: JSON map of device IDs to HMAC secrets (e.g., `{"GPS-001":"<secret>"}`)

---

## Supabase Database Setup and Migrations

In your own Supabase project's **SQL Editor**, execute `backend/migrations/` in numeric order:
1. `001_initial_schema.sql`
2. `002_rls_policies.sql`
3. `003_seed_hospitals.sql`
4. `004_fix_rls_and_home_hospital.sql`
5. `005_gps_devices.sql`
6. `006_hospital_staff_and_sync.sql`
7. `007_deactivate_two_hospitals.sql`
8. `008_provision_hospital_staff.sql` (after creating Auth users in Supabase Auth)
9. `009_mission_priority_updates.sql`

---

## Server Startup Instructions

```powershell
python run_server.py
```
- Officer Dashboard: `http://127.0.0.1:8000/`
- Driver PWA: `http://127.0.0.1:8000/driver`
- Hospital Portal: `http://127.0.0.1:8000/hospital`

---

## Virtual GPS and Traffic Simulation Setup

- **Virtual GPS Simulator:**
  ```powershell
  python scripts/dev_gps_device_client.py --help
  ```
- **Repeatable Hackathon Demo Script:** See [docs/HACKATHON_DEMO_GUIDE.md](docs/HACKATHON_DEMO_GUIDE.md) and `scripts/run_hackathon_demo.py`.
- **SUMO Signal Benchmark:**
  ```powershell
  python ml/benchmark_sumo_signals.py
  ```

---

## Mobile Access Using Cloudflare Tunnel

To test smartphone GPS, PWA installation, and mobile responsiveness over HTTPS/WSS:
```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```
Open the generated `https://<random>.trycloudflare.com/driver` URL on your mobile device. Do not hardcode temporary tunnel hostnames in code, and rotate any demonstration passwords before public exposure.

---

## Actual AI Model Evaluation Results

Model: `lgbm-queue-blr-v1.0.0` (see [MODEL_CARD.md](MODEL_CARD.md) and [DATASET_CARD.md](DATASET_CARD.md)), trained on `656` **SUMO-simulated** clearance events (`GroupShuffleSplit` by `simulation_run_id`, held-out test set = `107` rows):

| Model | Test MAE (s) | Test RMSE (s) | Test R² |
| --- | ---: | ---: | ---: |
| Mathematical Baseline | `3.056` | `4.768` | `0.5464` |
| **LightGBM (`lgbm-queue-blr-v1.0.0`)** | **`2.070`** | **`3.751`** | **`0.7193`** |

- Validation-calibrated conformal `[q10, q90]` coverage on held-out test set: **`87.85%`** (mean interval width `5.753 s`).
- Real-world field accuracy is **unverified** (`real_world_labels_available: false`).

---

## Actual SUMO Benchmark Results

Authoritative artifact: `ml/artifacts/phase_i_benchmark_report.json` (`80` Eclipse SUMO 1.28.0 + TraCI simulation runs: `5` strategies × `8` scenarios × `2` seeds; **simulation results only**):

| Strategy | Completed | Avg Amb Journey (s) | Median Amb Journey (s) | Avg Amb Wait (s) | Avg Cross-Traffic Delay (s) | Median Cross-Traffic Delay (s) | Safety Violations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `fixed_time` | 14 / 16 | 63.14 | 65.75 | 10.96 | 9.62 | 10.25 | 0 |
| `reactive` | 14 / 16 | 56.14 | 56.00 | 5.46 | 8.93 | 9.11 | 0 |
| `predictive_math` | 14 / 16 | 55.32 | 48.50 | 4.36 | 11.06 | 9.89 | 0 |
| `predictive_lgbm` | 14 / 16 | 54.14 | 46.50 | 4.07 | 12.50 | 13.45 | 0 |
| **`adaptive_lgbm`** | **14 / 16** | **55.29** | **49.00** | **5.14** | **11.16** | **9.75** | **0** |

- **Key Trade-off:** `adaptive_lgbm` achieves an approximately **12.4% reduction** in average ambulance journey time compared with `fixed_time` (`55.29 s` vs `63.14 s`) while reducing **median cross-traffic delay by 27.5%** compared with `predictive_lgbm` (`9.75 s` vs `13.45 s`), with `0` simulated signal safety violations.
- **Downstream Congestion Failure:** `2 / 16` runs per strategy (`downstream_blocked`, `900 veh/h` slow exit blocker) ended `INCOMPLETE` because upstream signal preemption cannot physically clear saturated downstream exit roads.

---

## Testing Instructions

- **Automated Python Test Suite:**
  ```powershell
  python -m pytest tests/ -v
  ```
- **Frontend JavaScript Syntax Check:**
  ```powershell
  Get-ChildItem -Path frontend -Recurse -Filter "*.js" | Where-Object { $_.FullName -notmatch "\\vendor\\" } | ForEach-Object { node --check $_.FullName }
  ```

---

## Known Limitations

- Traffic signal control and SUMO metrics are **simulation-only** (`real_world_signals_connected: false`).
- AI queue-clearance model is trained on SUMO-simulated data, not real-world Bengaluru field measurements.
- Camera vision uses local recorded `.mp4` files, not live municipal CCTV streams.
- Physical ESP32 + NEO-6M hardware has not been tested in this environment.

See [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) for details.

---

## Future Development Possibilities

- Calibration and validation of LightGBM queue-clearance predictions against real-world Bengaluru field observations.
- Multi-junction corridor green-wave synchronization across connected intersections.
- Self-hosted regional OSRM instance for deterministic routing SLAs.
- Native hardware field testing with ESP32 + NEO-6M GPS modules.

---

## Team Shadow Stack & Documentation

- **Team:** Shadow Stack
- **Key Docs:** [ARCHITECTURE.md](docs/ARCHITECTURE.md) | [PROJECT_PROGRESS.md](PROJECT_PROGRESS.md) | [SECURITY.md](SECURITY.md) | [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | [CONTRIBUTING.md](CONTRIBUTING.md) | [FINAL_VERIFICATION_REPORT.md](docs/FINAL_VERIFICATION_REPORT.md)
