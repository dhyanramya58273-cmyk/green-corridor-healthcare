# Hackathon Demonstration Guide — Green Corridor (Healthcare)

**Duration:** ~5 minutes  
**Apps Required:** Officer (`/`), Driver (`/driver`), Hospital (`/hospital`)

---

## 1. Automated Repeatable Demo Script (`scripts/run_hackathon_demo.py`)

Set your test credentials in environment variables (never hardcode passwords in files):
```powershell
$env:DEMO_BASE_URL = "http://127.0.0.1:8000"
$env:DEMO_DRIVER1_ID = "<driver-1-staff-id>"
$env:DEMO_DRIVER1_PASS = "<driver-1-password>"
$env:DEMO_DRIVER2_ID = "<driver-2-staff-id>"
$env:DEMO_DRIVER2_PASS = "<driver-2-password>"
$env:DEMO_OFFICER_ID = "<officer-staff-id>"
$env:DEMO_OFFICER_PASS = "<officer-password>"
$env:DEMO_HOSP_STAFF_ID = "<hospital-staff-id>"
$env:DEMO_HOSP_STAFF_PASS = "<hospital-staff-password>"
$env:DEMO_HOSPITAL_ID = "HOSP-BLR-01"
$env:GPS_DEVICE_SECRETS = '{"GPS-001":"<secret-1>","GPS-002":"<secret-2>"}'

python scripts/run_hackathon_demo.py
```

---

## 2. Live Interactive Demo Sequence (Three-Way Sync)
1. **Sign In (3 Portals):** Open Officer (`/`), Driver (`/driver`), and Hospital (`/hospital` with `Victoria Hospital (K.R. Market)`).
2. **Stage 1 — Destination-Free Response:** On Driver, select `P3 — Routine` and tap **Activate Emergency**. Notice Officer sees the live ambulance immediately, while Hospital receives **nothing** yet.
3. **Predictive Junction Advisory:** Virtual GPS moves the ambulance toward Hudson Circle (`JNC-BLR-02`). Officer **Junction Control** displays YOLO11n direction-wise counts, LightGBM queue clearance prediction + conformal interval, and simulated `PREPARING`/`EMERGENCY_GREEN` state.
4. **Dynamic Priority Escalation & Conflict:** Activate a second ambulance (`P2`) approaching the same junction, then tap **Change Mission Priority** on Driver 1 to escalate `P3 -> P1` with confirmation. Watch Officer advisories re-arbitrate in real time without restarting the mission.
5. **Stage 2 — Hospital Selection & Acknowledgment:** Tap **Reached Emergency Location**, select `Victoria Hospital`, and tap **Start Patient Transport**. The Hospital Portal receives the incoming card + optional chime (muteable via `Sound: On/Muted`). Click **Acknowledge Incoming** on Hospital — Driver and Officer update immediately.
6. **Arrival, Handover & Analytics:** Complete arrival on Driver (route clears cleanly on all maps), confirm **Patient Handover** on Hospital, and open Officer **AI Analytics** to show the LightGBM evaluation (`MAE 2.070 s`, `R² 0.7193`) and 80-run SUMO TraCI benchmark (`adaptive_lgbm` reducing median cross-traffic delay from `13.45 s` to `9.75 s` with `0` safety violations).
