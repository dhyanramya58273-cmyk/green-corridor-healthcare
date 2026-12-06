# Phase H — Three-Way Synchronization Verification Report

Verified via `tests/test_phase_h_hospital_and_pwa.py`:
1. **Stage 1 Isolation:** Activating `RESPOND` (destination-free) or previewing hospitals does **not** notify any hospital.
2. **Stage 2 Notification:** Transitioning to `TRANSPORTING_PATIENT` with a committed `destination_hospital_id` notifies **only** that hospital via WebSocket (`/ws`) and `GET /api/v1/hospital/incoming`.
3. **Cross-Hospital Isolation:** Staff at `HOSP-BLR-02` cannot view, acknowledge, or receive WebSocket updates for missions destined to `HOSP-BLR-01` (`403 FORBIDDEN`).
4. **Three-Way Acknowledgment:** Hospital staff `POST /api/v1/hospital/missions/{id}/acknowledge` broadcasts `HOSPITAL_ACK_UPDATED` to Driver, Officer, and Hospital simultaneously.
5. **Destination Change Withdrawal:** `POST /api/v1/missions/{id}/change-destination` sends `HOSPITAL_INCOMING_UPDATED` (`withdrawn=true`) to the previous hospital and notifies the newly committed hospital.
6. **Arrival vs Handover Separation:** `POST /api/v1/missions/{id}/complete` clears the active road route immediately (`route=None`, withdrawing traffic advisories), removes the mission from `/api/v1/hospital/incoming`, and preserves it in `/api/v1/hospital/history` where staff can confirm `POST /api/v1/hospital/missions/{id}/handover` as a distinct timestamped event.
