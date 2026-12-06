"""
Phase D — Camera-Based Traffic Detection & Junction Monitoring API
Protected by OFFICER role.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from ..core.security import require_officer
from ..models.schemas import AuthUserOut
from ..services.camera_vision_service import APPROACHES, camera_vision_service
from ..services.traffic_observation_store import observation_store

router = APIRouter(prefix="/api/v1/cameras", tags=["cameras"])


class AssignCameraRequest(BaseModel):
    approach: str = Field(..., description="North, South, East, or West")
    video_filename: Optional[str] = Field(
        default=None,
        description="Discovered video filename in videos/, or null to unassign",
    )
    roi: Optional[Tuple[float, float, float, float]] = Field(
        default=None,
        description="Optional normalized [x1, y1, x2, y2] approach detection region",
    )
    downstream_roi: Optional[Tuple[float, float, float, float]] = Field(
        default=None,
        description="Optional normalized [x1, y1, x2, y2] downstream occupancy region",
    )


@router.get("/videos")
async def list_discovered_videos(
    _user: AuthUserOut = Depends(require_officer),
) -> dict:
    videos = [asdict(v) for v in camera_vision_service.discover_videos()]
    return {
        "footage_source": "RECORDED_DEMO_FOOTAGE",
        "is_live_cctv": False,
        "videos": videos,
    }


@router.get("/junctions")
async def get_junction_cameras(
    start_workers: bool = Query(default=True),
    _user: AuthUserOut = Depends(require_officer),
) -> dict:
    junctions = camera_vision_service.get_all_junctions(start_workers=start_workers)
    return {
        "footage_source": "RECORDED_DEMO_FOOTAGE",
        "footage_label": "Recorded Demo Footage (Not Live CCTV)",
        "is_live_cctv": False,
        "active_workers": camera_vision_service.active_worker_count(),
        "junctions": junctions,
    }


@router.post("/junctions/{junction_id}/assign")
async def assign_junction_camera(
    junction_id: str,
    body: AssignCameraRequest,
    _user: AuthUserOut = Depends(require_officer),
) -> dict:
    if body.approach not in APPROACHES:
        raise HTTPException(status_code=422, detail=f"Invalid approach: {body.approach}")
    try:
        updated = camera_vision_service.assign_approach(
            junction_id,
            body.approach,
            video_filename=body.video_filename,
            roi=body.roi,
            downstream_roi=body.downstream_roi,
            start_worker=True,
        )
        return updated
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/frame/{junction_id}/{approach}")
async def get_camera_frame(
    junction_id: str,
    approach: str,
    _user: AuthUserOut = Depends(require_officer),
) -> Response:
    if approach not in APPROACHES:
        raise HTTPException(status_code=422, detail=f"Invalid approach: {approach}")
    jpeg = camera_vision_service.get_annotated_frame(junction_id, approach)
    if jpeg is None:
        # If a video is assigned and worker is still warming up, return 204 instead of 404
        j_state = camera_vision_service.get_junction_state(junction_id, start_workers=False) if junction_id in camera_vision_service._junctions else None
        app_info = (j_state or {}).get("approaches", {}).get(approach, {})
        if app_info.get("video_filename") and app_info.get("status") in ("STARTING", "IDLE"):
            return Response(status_code=204, headers={"Cache-Control": "no-store, max-age=0"})
        raise HTTPException(
            status_code=404,
            detail=f"Camera frame unavailable for {junction_id} ({approach})",
        )
    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store, max-age=0"},
    )


@router.get("/observations")
async def get_recent_observations(
    limit: int = Query(default=50, ge=1, le=500),
    junction_id: Optional[str] = Query(default=None),
    _user: AuthUserOut = Depends(require_officer),
) -> dict:
    items = observation_store.read_recent(limit=limit, junction_id=junction_id)
    return {
        "footage_source": "RECORDED_DEMO_FOOTAGE",
        "is_live_cctv": False,
        "count": len(items),
        "observations": items,
    }
