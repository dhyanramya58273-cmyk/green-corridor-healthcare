# Third-Party Notices & License Compatibility

**Project:** Green Corridor — AI-Powered Ambulance Coordination (Team Shadow Stack)

This document lists the third-party software libraries, AI models, map services, and media assets used in this repository, along with their licenses, attribution requirements, and redistribution notes.

---

## 1. Python Backend & ML Dependencies

| Asset / Dependency | Source | License | Attribution / Redistribution Notes |
| --- | --- | --- | --- |
| **Ultralytics (`yolo11n.pt`)** | Ultralytics (`github.com/ultralytics/ultralytics`) | **AGPL-3.0** (or Ultralytics Enterprise License) | Copyleft AGPL-3.0 requires network-accessible derivative works using Ultralytics weights/code to be licensed compatibly under AGPL-3.0 unless a commercial Ultralytics license is obtained. |
| **FastAPI / Starlette / Pydantic / Uvicorn** | PyPI (`fastapi`, `starlette`, `pydantic`, `uvicorn`) | **MIT / BSD-3-Clause** | Permissive licenses; retain upstream copyright notices. |
| **LightGBM** | Microsoft (`github.com/microsoft/LightGBM`) | **MIT** | Permissive license; model artifacts (`ml/artifacts/lgbm_queue_model.*`) are trained on SUMO-simulated data. |
| **scikit-learn / NumPy / pandas / SciPy / joblib** | PyPI scientific Python stack | **BSD-3-Clause** | Permissive licenses. |
| **OpenCV (`opencv-python-headless`)** | OpenCV (`opencv.org`) | **Apache-2.0** | Permissive license. |
| **PyTorch (`torch`, `torchvision`)** | PyTorch (`pytorch.org`) | **BSD-3-Clause** | Permissive license. |
| **httpx / python-dotenv / pytest** | PyPI | **BSD-3-Clause / MIT** | Permissive licenses. |

---

## 2. Frontend, Maps & Routing Services

| Asset / Dependency | Source | License / Terms | Attribution / Redistribution Notes |
| --- | --- | --- | --- |
| **Leaflet** | `leafletjs.com` (bundled in `frontend/shared/assets/leaflet/`) | **BSD-2-Clause** | Retain Leaflet copyright and BSD-2-Clause notice. |
| **OpenStreetMap Map Tiles** | `openstreetmap.org` | **ODbL / CC-BY-SA 2.0** | Required attribution: `© OpenStreetMap contributors`. Subject to OSM tile usage policy. |
| **OSRM Routing API** | `router.project-osrm.org` & `routing.openstreetmap.de` | **BSD-2-Clause** (OSRM software) | Public demo servers are best-effort; self-host OSRM for production SLAs. |
| **Lucide Icons** | `lucide.dev` (`frontend/shared/icons/lucide.js`) | **ISC** | Permissive license. |
| **Google Fonts (`Inter`)** | `fonts.googleapis.com` | **SIL Open Font License 1.1** | Loaded via `<link>` at runtime; not redistributed in repo. |

---

## 3. Simulation & Database

| Asset / Dependency | Source | License | Notes |
| --- | --- | --- | --- |
| **Eclipse SUMO & TraCI** | Eclipse Foundation (`eclipse.dev/sumo`) | **EPL-2.0** | External simulator installed separately by developer for benchmarks (`ml/benchmark_sumo_signals.py`). |
| **Supabase (Auth + PostgreSQL/PostgREST)** | `supabase.com` | **Apache-2.0** (self-hosted stack) / SaaS | Developer supplies their own Supabase project URL and keys via `.env`. |

---

## 4. Traffic Video Assets (Excluded from Git Repository)

| Asset | Source | Redistribution Status |
| --- | --- | --- |
| **Getty Images Preview Clips (`gettyimages-*.mp4`)** | Getty Images | **Excluded** — watermarked preview clips without public redistribution rights. |
| **4K Pexels Traffic Videos (`12937233_*`, `12954360_*`, `13105436_*`, `13105470_*`)** | Pexels (Pexels License) | **Excluded from Git** due to `674.82 MB` size (exceeds GitHub 100 MiB file limit); developers can place local `.mp4` traffic clips in `videos/`. |

---

## 5. Project License Recommendation (Pending Team Approval)

- **Recommended License:** **GNU Affero General Public License v3.0 (`AGPL-3.0`)** if distributing `yolo11n.pt` and `ultralytics` directly in the repository without an Ultralytics commercial license.
- **Alternative:** **MIT License** *only* if `ultralytics` / `yolo11n.pt` is decoupled as an optional external plugin or commercial license is acquired.
- **Status:** No `LICENSE` file has been applied yet; awaiting Team Shadow Stack approval.
