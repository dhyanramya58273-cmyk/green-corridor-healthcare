"""Hospital Directory Endpoints — Green Corridor (Healthcare)."""

from __future__ import annotations

from typing import List
from fastapi import APIRouter, Depends

from ..core.security import get_current_user
from ..models.schemas import AuthUserOut, HospitalOut
from ..services.hospital_directory import VERIFIED_BENGALURU_HOSPITALS

router = APIRouter(prefix="/api/v1/hospitals", tags=["hospitals"])


@router.get("", response_model=List[HospitalOut])
async def list_hospitals(_user: AuthUserOut = Depends(get_current_user)) -> List[HospitalOut]:
    return VERIFIED_BENGALURU_HOSPITALS
