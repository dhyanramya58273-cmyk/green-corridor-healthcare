# Pending Backend Integrations (Phase 2+)

Phase 1 delivers the complete frontend architecture and local demonstration state only. The following backend and external integrations are intentionally deferred:

1. **Authentication & RBAC Service:** Replace `ApiServiceInterface.authenticateDriver()` mock with token-based driver and officer authentication.
2. **Fleet & Mission Telemetry Backend:** Persistent mission creation (`POST /api/v1/missions/activate`), stage transitions, and WebSocket live updates.
3. **Dedicated Vehicle GPS & Smartphone GPS Ingestion:** Hardware tracker telemetry stream (`Dedicated Vehicle GPS`) and mobile fallback ingestion.
4. **Authoritative ETA & Traffic Service:** Server-side ETA calculation combining live GPS history, road geometry, and traffic feeds.
5. **Camera-Assisted Junction Monitoring:** CCTV stream ingestion, lane-wise stopped vehicle detection, and downstream occupancy estimation (currently displays `Camera unavailable`).
6. **Predictive Queue Clearance & Signal Preemption Engine:** ML queue clearance prediction, multi-ambulance conflict arbitration, and municipal signal controller integration (currently out of scope).
7. **Analytics & Mission History Persistence:** Historical response times, junction wait times, and preemption decision audit logs.
