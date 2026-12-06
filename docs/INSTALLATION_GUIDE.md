# Windows Installation & Startup Guide — Green Corridor (Healthcare)

**Target OS:** Windows 10 / 11 (Python 3.12+)  
**Apps Served:** Officer Dashboard (`/`), Driver PWA (`/driver`), Hospital Portal (`/hospital`)

---

## 1. Prerequisites
1. **Python 3.12+** (`python --version`)
2. **Node.js 18+** (optional, for `node --check` frontend verification)
3. **Eclipse SUMO 1.28.0+** (optional, only needed to re-run `ml/benchmark_sumo_signals.py` or `ml/generate_sumo_dataset.py`)
4. **Cloudflare Tunnel (`cloudflared`)** (optional, for remote mobile HTTPS/WSS access)

---

## 2. Install Python Dependencies
From the project root (`green_corridor_healthcare`):
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
```

---

## 3. Configure Supabase Database
1. Create a Supabase project and open the **SQL Editor**.
2. Execute the migrations in `backend/migrations/` **in exact numeric order**:
   - `001_initial_schema.sql`
   - `002_rls_policies.sql`
   - `003_seed_hospitals.sql`
   - `004_fix_rls_and_home_hospital.sql`
   - `005_gps_devices.sql`
   - `006_hospital_staff_and_sync.sql`
   - `007_deactivate_two_hospitals.sql`
   - `008_provision_hospital_staff.sql` (after creating Supabase Auth users for `HST-001`..`HST-012`)
   - `009_mission_priority_updates.sql`
3. Verify RLS remains enabled on all tables. Do **not** store plain passwords in SQL.

---

## 4. Configure `.env`
Copy `.env.example` to `.env` in the project root and populate your local values:
```powershell
Copy-Item .env.example .env
```
Required keys in `.env`:
- `SUPABASE_URL`
- `SUPABASE_ANON_KEY`
- `SUPABASE_SERVICE_ROLE_KEY` (server-side only; never exposed to frontend)
- `DATABASE_URL`
- `GPS_DEVICE_SECRETS` (JSON map, e.g. `{"GPS-001":"<secret>","GPS-002":"<secret>"}`)
- `ALLOWED_ORIGINS` (include your local URL and any Cloudflare HTTPS origin)
- `TRUSTED_PROXY_IPS` (default `127.0.0.1,::1` for local Cloudflare Tunnel / reverse proxy)

---

## 5. Start FastAPI Server
```powershell
python run_server.py
```
> **Single-Worker Note:** `run_server.py` enforces `workers=1` and `proxy_headers=False` so `InMemoryRateLimiter`, camera worker threads, and WebSocket room state stay consistent per process.

Local URLs:
- Officer Dashboard: `http://127.0.0.1:8000/`
- Driver PWA: `http://127.0.0.1:8000/driver`
- Hospital Portal: `http://127.0.0.1:8000/hospital`

---

## 6. Optional Docker Deployment (CPU, No GPU Required)
```bash
docker build -t green-corridor-healthcare .
docker run -d -p 8000:8000 --env-file .env -v "$(pwd)/videos:/app/videos" green-corridor-healthcare
```
Do not bake `.env` or Supabase credentials into Docker image layers.

---

## 7. Expose via Cloudflare Tunnel (HTTPS / WSS for Mobile Testing)
In a second PowerShell window:
```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```
Open the generated `https://<random>.trycloudflare.com` URL on your phone or desktop:
- All frontend REST calls use relative `/api/v1/*` paths.
- WebSockets automatically upgrade to `wss://<host>/ws` over HTTPS.
- Remember to update `ALLOWED_ORIGINS` if strict origin checking is enabled for production domains, and rotate any weak demonstration passwords before public exposure.
