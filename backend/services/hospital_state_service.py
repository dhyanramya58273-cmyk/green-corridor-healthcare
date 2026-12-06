"""
Phase H — Hospital Availability & Readiness Service
Green Corridor (Healthcare) — Bengaluru

Never fabricates bed availability: defaults to `NOT_REPORTED` ("Not reported")
until authorized hospital staff explicitly submit an update.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, Optional

from ..core.exceptions import AppError
from ..models.enums import HospitalReadinessStatus
from ..models.schemas import AuthUserOut, HospitalAvailabilityIn, HospitalAvailabilityOut
from . import hospital_directory, supabase_service

READINESS_LABELS: Dict[HospitalReadinessStatus, str] = {
    HospitalReadinessStatus.NOT_REPORTED: "Not reported",
    HospitalReadinessStatus.READY: "Ready for Emergency",
    HospitalReadinessStatus.LIMITED: "Limited Capacity",
    HospitalReadinessStatus.DIVERTING: "Diverting / Full",
}


class HospitalStateService:
    def __init__(self) -> None:
        self._availability: Dict[str, HospitalAvailabilityOut] = {}

    def get_availability(self, hospital_id: str) -> HospitalAvailabilityOut:
        hosp = hospital_directory.get_hospital(hospital_id)
        if not hosp:
            raise AppError(404, "HOSPITAL_NOT_FOUND", "Hospital not found in directory.")
        existing = self._availability.get(hospital_id)
        if existing is not None:
            return existing
        return HospitalAvailabilityOut(
            hospital_id=hosp.id,
            hospital_name=hosp.hospital_name,
            emergency_readiness=HospitalReadinessStatus.NOT_REPORTED,
            readiness_label="Not reported",
            available_beds=None,
            icu_beds_available=None,
            notes=None,
            updated_by_staff_id=None,
            updated_at=None,
        )

    async def update_availability(
        self,
        user: AuthUserOut,
        req: HospitalAvailabilityIn,
        access_token: Optional[str] = None,
    ) -> HospitalAvailabilityOut:
        hosp_id = user.assigned_hospital_id
        if not hosp_id:
            raise AppError(403, "HOSPITAL_NOT_ASSIGNED", "No hospital assigned.")
        hosp = hospital_directory.get_hospital(hosp_id)
        if not hosp:
            raise AppError(404, "HOSPITAL_NOT_FOUND", "Assigned hospital not found.")

        now = datetime.now(timezone.utc)
        out = HospitalAvailabilityOut(
            hospital_id=hosp.id,
            hospital_name=hosp.hospital_name,
            emergency_readiness=req.emergency_readiness,
            readiness_label=READINESS_LABELS.get(req.emergency_readiness, req.emergency_readiness.value),
            available_beds=req.available_beds,
            icu_beds_available=req.icu_beds_available,
            notes=req.notes.strip() if req.notes else None,
            updated_by_staff_id=user.staff_id,
            updated_at=now,
        )
        self._availability[hosp_id] = out

        # Persist to Supabase hospital_availability if configured
        await supabase_service.postgrest_insert(
            "hospital_availability",
            {
                "hospital_id": hosp.id,
                "emergency_readiness": req.emergency_readiness.value,
                "available_beds": req.available_beds,
                "icu_beds_available": req.icu_beds_available,
                "notes": out.notes,
                "updated_by_staff_id": user.staff_id,
                "updated_at": now.isoformat(),
            },
            access_token=access_token,
            upsert=True,
        )
        return out

    def reset_for_tests(self) -> None:
        self._availability.clear()


hospital_state_service = HospitalStateService()
