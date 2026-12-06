# Known Limitations — Green Corridor (Healthcare)

1. **Simulation-Only Traffic Signals (`real_world_signals_connected: false`):**
   - No physical Bengaluru municipal traffic signal controllers are connected. All signal phases, countdowns, and `YELLOW`/`ALL_RED` transitions run in software simulation (`signal_simulation_service.py`) and Eclipse SUMO (`ml/benchmark_sumo_signals.py`).
2. **SUMO-Simulated AI Training Data (`real_world_labels_available: false`):**
   - `lgbm-queue-blr-v1.0.0` is trained on `656` SUMO-simulated queue clearance events (`ml/datasets/sumo_queue_clearance.csv`), not real-world Bengaluru field measurements.
3. **Physical Downstream Gridlock (`downstream_blocked`):**
   - In the 80-run SUMO benchmark, `2/16` runs per strategy (`downstream_blocked` at `900 veh/h`, `2.0 m/s` exit-edge blocker flow) ended `INCOMPLETE`. Upstream signal preemption cannot physically clear a saturated exit road; the advisory engine surfaces `BLOCKED` instead.
4. **Recorded Video Feeds (`is_live_cctv: false`):**
   - Camera vehicle detection (`camera_vision_service.py`) processes local `.mp4` files rather than live municipal CCTV RTSP streams. The release ZIP includes only the 4 royalty-free Pexels traffic videos (`12937233_*`, `12954360_*`, `13105436_*`, `13105470_*`) and excludes `gettyimages-*` clips that lack public redistribution rights.
5. **Public OSRM Dependency:**
   - Road routing relies on `router.project-osrm.org` (with `routing.openstreetmap.de` fallback). By design, straight-line routes are never fabricated if both routing services are unreachable; an unavailable state is shown instead.
6. **Hardware & Live Browser Verification Scope:**
   - Physical ESP32 + NEO-6M hardware (`hardware/esp32_emergency_gps_tracker.ino`) is untested in this environment (verified via the HMAC v2 virtual GPS simulator).
   - Live browser audio autoplay policies may block the Hospital Portal Web Audio chime until the user interacts with the page (click/tap).
