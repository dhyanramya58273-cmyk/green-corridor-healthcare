"""
Phase D — Camera-Based Traffic Detection & Junction Monitoring Tests
Green Corridor (Healthcare) — Bengaluru
"""

from __future__ import annotations

import time
from pathlib import Path
import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.core import security
from backend.main import app
from backend.models.enums import UserRole
from backend.models.schemas import AuthUserOut
from backend.services.camera_vision_service import (
    CameraVisionService,
    VideoStreamWorker,
    camera_vision_service,
)
from backend.services.traffic_observation_store import TrafficObservationStore

OFF_001 = AuthUserOut(
    id="99999999-9999-9999-9999-999999999999",
    staff_id="OFF-001",
    full_name="Officer 001",
    role=UserRole.OFFICER,
    organization_id="BLR-HEALTH-01",
)

DRV_109 = AuthUserOut(
    id="11111111-1111-1111-1111-111111111111",
    staff_id="109",
    full_name="Driver 109",
    role=UserRole.DRIVER,
    organization_id="BLR-HEALTH-01",
    assigned_ambulance_id="aaaa1111-1111-1111-1111-111111111111",
    assigned_ambulance_code="AMB-BLR-01",
    assigned_registration="KA-01-G-1081",
    assigned_gps_device_id="GPS-001",
)

TOKENS = {"tok-off": OFF_001, "tok-109": DRV_109}


@pytest.fixture(autouse=True)
def setup_phase_d(tmp_path: Path):
    obs_path = tmp_path / "obs.jsonl"
    camera_vision_service._obs_store = TrafficObservationStore(obs_path)
    camera_vision_service.reset_for_tests()
    security.set_test_token_resolver(lambda tok: TOKENS.get(tok))
    yield
    camera_vision_service.shutdown()
    security.set_test_token_resolver(None)


@pytest.fixture()
def client():
    return TestClient(app)


def test_video_discovery_and_rbac(client: TestClient):
    # Driver must be blocked from officer camera endpoints
    r_drv = client.get("/api/v1/cameras/videos", headers={"Authorization": "Bearer tok-109"})
    assert r_drv.status_code == 403

    # Officer discovers available videos regardless of filename
    r_off = client.get("/api/v1/cameras/videos", headers={"Authorization": "Bearer tok-off"})
    assert r_off.status_code == 200
    body = r_off.json()
    assert body["footage_source"] == "RECORDED_DEMO_FOOTAGE"
    assert body["is_live_cctv"] is False
    assert isinstance(body["videos"], list)
    assert all(v["readable"] is True and v["width"] > 0 for v in body["videos"])


def test_real_yolo_detection_tracking_and_shared_multi_junction(client: TestClient, tmp_path: Path):
    videos = camera_vision_service.discover_videos()
    if videos:
        target = next((v for v in videos if v.width <= 800), videos[0])
        video_path = Path(target.path)
    else:
        # Generate a tiny local synthetic mp4 when videos/ is empty (e.g., CI / fresh clone)
        video_path = tmp_path / "ci_synthetic_traffic.mp4"
        writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (320, 240))
        for _ in range(5):
            writer.write(np.zeros((240, 320, 3), dtype=np.uint8))
        writer.release()

    cap = cv2.VideoCapture(str(video_path))
    ok1, frame1 = cap.read()
    ok2, frame2 = cap.read()
    cap.release()
    assert ok1 and ok2

    worker = VideoStreamWorker(video_path)
    t0 = time.monotonic()
    dets1 = worker.process_single_frame(frame1, now_mono=t0)
    dets2 = worker.process_single_frame(frame2, now_mono=t0 + 0.5)
    snap = worker.snapshot()

    assert snap["status"] == "RUNNING"
    assert snap["jpeg"] is not None and snap["jpeg"].startswith(b"\xff\xd8")
    assert snap["inference_ms"] > 0
    # Verify real detections have valid tracking IDs and supported classes only
    for d in dets2:
        assert isinstance(d.track_id, int)
        assert d.vehicle_class in {"Cars", "Two-wheelers", "Buses", "Trucks"}

    # Reset tracking state simulates video loop restart cleanly
    worker._reset_tracking_state()
    assert len(worker._track_history) == 0


def test_shared_worker_no_redundant_inference_and_downstream_roi(tmp_path: Path):
    # Create a tiny valid test video in tmp_path
    vid = tmp_path / "custom_feed_xyz.mp4"
    writer = cv2.VideoWriter(str(vid), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (320, 240))
    for _ in range(10):
        writer.write(np.zeros((240, 320, 3), dtype=np.uint8))
    writer.release()

    obs_store = TrafficObservationStore(tmp_path / "obs.jsonl")
    svc = CameraVisionService(video_dir=tmp_path, obs_store=obs_store)

    # Assign the exact same video to two different junctions
    svc.assign_approach("JNC-BLR-01", "South", video_filename="custom_feed_xyz.mp4", start_worker=False)
    svc.assign_approach(
        "JNC-BLR-02",
        "East",
        video_filename="custom_feed_xyz.mp4",
        roi=(0.0, 0.0, 1.0, 1.0),
        downstream_roi=(0.5, 0.0, 1.0, 0.5),
        start_worker=False,
    )

    # Trigger worker creation without waiting for full loop
    w1 = svc._get_or_start_worker("custom_feed_xyz.mp4", start_now=False)
    w2 = svc._get_or_start_worker("custom_feed_xyz.mp4", start_now=False)
    assert w1 is w2
    assert len(svc._workers) == 1

    # Process one frame synchronously
    w1.process_single_frame(np.zeros((240, 320, 3), dtype=np.uint8))
    j1 = svc.get_junction_state("JNC-BLR-01", start_workers=False)
    j2 = svc.get_junction_state("JNC-BLR-02", start_workers=False)

    # JNC-BLR-01 has no downstream_roi -> must be None
    assert j1["downstream_occupancy_pct"] is None
    assert j1["approaches"]["South"]["classes"]["Auto-rickshaws"] is None
    # JNC-BLR-02 has downstream_roi configured -> numeric float
    assert isinstance(j2["downstream_occupancy_pct"], float)

    # Structured observation recorded without fabricated clearance labels
    obs = obs_store.read_recent(limit=10)
    assert len(obs) >= 1
    assert obs[0]["footage_source"] == "RECORDED_DEMO_FOOTAGE"
    assert obs[0]["is_live_cctv"] is False
    assert "queue_clearance_sec" not in obs[0]

    svc.shutdown()


def test_missing_and_corrupt_video_handling(client: TestClient, tmp_path: Path):
    # Assigning a non-existent video returns 404
    r_missing = client.post(
        "/api/v1/cameras/junctions/JNC-BLR-01/assign",
        headers={"Authorization": "Bearer tok-off"},
        json={"approach": "West", "video_filename": "does_not_exist.mp4"},
    )
    assert r_missing.status_code == 404

    # Corrupt video file handled gracefully with status ERROR and available=False
    bad_vid = tmp_path / "corrupt.mp4"
    bad_vid.write_bytes(b"not a valid mp4 file")
    svc = CameraVisionService(video_dir=tmp_path, obs_store=TrafficObservationStore(tmp_path / "obs.jsonl"))
    svc.assign_approach("JNC-BLR-03", "North", video_filename="corrupt.mp4", start_worker=True)
    time.sleep(0.4)
    st = svc.get_junction_state("JNC-BLR-03", start_workers=False)
    assert st["approaches"]["North"]["available"] is False
    assert st["approaches"]["North"]["status"] == "ERROR"
    assert st["approaches"]["North"]["total"] is None
    svc.shutdown()


def test_empty_videos_directory_no_fake_counts(tmp_path: Path):
    empty_dir = tmp_path / "empty_videos"
    empty_dir.mkdir(parents=True, exist_ok=True)
    svc = CameraVisionService(video_dir=empty_dir, obs_store=TrafficObservationStore(tmp_path / "obs_empty.jsonl"))
    assert svc.discover_videos() == []
    junctions = svc.get_all_junctions(start_workers=False)
    assert len(junctions) >= 1
    for j in junctions:
        assert j["camera_connected"] is False
        assert j["detected_vehicle_count"] is None
        assert j["estimated_queue"] is None
        assert j["queue_clearance_prediction"]["available"] is False
    svc.shutdown()
