# Phase J — Performance & Resource Optimization Report

**Hardware:** Ryzen AI 7 laptop (`12` logical CPUs reported by `psutil`), 16 GB RAM, Windows  
**Measurement Script:** Direct in-process benchmark (`TestClient` + `psutil` + `LightGBM` + `YOLO11n` on `videos/gettyimages-1164848754-640_adpp.mp4`)

---

## 1. Measured Metrics

| Metric | Measured Result | Notes |
| --- | --- | --- |
| **Process RAM (FastAPI baseline)** | `123.9 MB` | Before loading YOLO model |
| **Process RAM (FastAPI + LightGBM + PyTorch/YOLO11n)** | `511.7 MB` | Well within 16 GB laptop budget |
| **`GET /api/v1/hospitals`** | `20.43 ms` | 10 active Bengaluru hospitals |
| **`POST /api/v1/missions/activate` (4 ambulances)** | `26.05 ms` total | ~`6.5 ms` per mission activation |
| **`GET /api/v1/hospital/incoming`** | `3.91 ms` | Hospital-isolated incoming queue |
| **WebSocket Delivery Round-Trip (`PATCH /priority` -> Driver + Officer WS)** | `4.28 ms` | Includes DB-hook check + JSON broadcast |
| **LightGBM Queue Clearance Inference (`100` calls)** | `1.305 ms` mean / `1.938 ms` p95 | Conformal `q10`/`q50`/`q90` prediction |
| **YOLO11n (`yolo11n.pt`) Frame Inference (`640x360`)** | `29.29 ms` mean (~`34.1 FPS`) | Warmed-up single-frame inference |

---

## 2. Resource & Architecture Audit Findings
- **HTTP Client Pooling (`supabase_service.py`, `routing_service.py`):** Per-event-loop pooled `httpx.AsyncClient` with `close_http_client()` on shutdown; no unclosed client leaks.
- **Shared Camera Workers (`camera_vision_service.py`):** One worker thread per unique video asset (`RECORDED_DEMO_FOOTAGE`), shared across junctions using the same feed (no duplicate YOLO workers).
- **WebSocket & Polling:** Single `RealtimeSocketClient` per app with revision ordering (`msg.revision < current.revision` ignored) so stale REST/WS responses cannot overwrite newer state.
- **Note on `GET /officers/fleet` (`1648.63 ms` in isolated test):** Caused solely by the test token triggering a live `postgrest_select("ambulances")` 401 network round-trip to Supabase; local state snapshot assembly itself is sub-millisecond.
