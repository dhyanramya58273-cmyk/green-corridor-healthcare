"""
Phase E — AI Queue Clearance Model, Evaluation & Backend Integration Tests
Green Corridor (Healthcare) — Bengaluru
"""

from __future__ import annotations

import json
from pathlib import Path
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.core import security
from backend.main import app
from backend.models.enums import UserRole
from backend.models.schemas import AuthUserOut
from backend.services.queue_clearance_service import QueueClearanceService, queue_clearance_service
from ml.feature_schema import MODEL_VERSION, build_and_validate_features
from ml.train_and_evaluate import DEFAULT_DATASET_PATH, train_and_evaluate
from ml.validate_dataset import assert_no_group_leakage, validate_and_clean_dataset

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
def setup_phase_e():
    security.set_test_token_resolver(lambda tok: TOKENS.get(tok))
    queue_clearance_service.reload()
    yield
    security.set_test_token_resolver(None)


@pytest.fixture()
def client():
    return TestClient(app)


def test_feature_schema_validation_and_missing_downstream():
    # Valid observation without downstream_occupancy_pct -> NaN preserved, not fabricated
    res = build_and_validate_features(
        {
            "stopped_vehicle_count": 8,
            "total_vehicle_count": 10,
            "car_count": 5,
            "motorcycle_count": 2,
            "bus_count": 1,
            "truck_count": 0,
            "usable_lanes": 2,
            "downstream_occupancy_pct": None,
        }
    )
    assert res.valid is True
    assert res.features is not None
    assert res.features["downstream_occupancy_pct"] != res.features["downstream_occupancy_pct"]  # NaN

    # Missing usable_lanes -> invalid
    bad_lanes = build_and_validate_features({"stopped_vehicle_count": 5, "usable_lanes": None})
    assert bad_lanes.valid is False

    # Out-of-distribution stopped count -> rejected
    ood = build_and_validate_features({"stopped_vehicle_count": 500, "usable_lanes": 2})
    assert ood.valid is False


def test_dataset_validation_and_leakage_prevention():
    raw_df = pd.read_csv(DEFAULT_DATASET_PATH)
    cleaned, audit = validate_and_clean_dataset(raw_df)
    assert audit.valid is True
    assert audit.total_rows >= 500
    assert audit.unique_groups == 36

    # Verify assert_no_group_leakage catches overlapping simulation_run_id
    overlap_a = cleaned.iloc[:10].copy()
    overlap_b = cleaned.iloc[5:15].copy()
    overlap_c = cleaned.iloc[15:25].copy()
    with pytest.raises(AssertionError):
        assert_no_group_leakage(overlap_a, overlap_b, overlap_c)


def test_reproducible_training_and_evaluation(tmp_path: Path):
    rep1 = train_and_evaluate(DEFAULT_DATASET_PATH, tmp_path / "run1", seed=42)
    rep2 = train_and_evaluate(DEFAULT_DATASET_PATH, tmp_path / "run2", seed=42)

    assert rep1["overall_test_metrics"]["lightgbm"] == rep2["overall_test_metrics"]["lightgbm"]
    assert rep1["overall_test_metrics"]["mathematical_baseline"] == rep2["overall_test_metrics"]["mathematical_baseline"]
    assert rep1["splits"] == rep2["splits"]
    assert (tmp_path / "run1" / "plots" / "actual_vs_predicted.png").exists()


def test_inference_service_and_missing_or_stale_handling(tmp_path: Path):
    # 1. Missing model directory -> unavailable status, no crash
    missing_svc = QueueClearanceService(artifacts_dir=tmp_path / "empty_models")
    out_missing = missing_svc.predict_from_camera_observation(
        camera_available=True,
        stopped_vehicle_count=8,
        total_vehicle_count=10,
        classes={"Cars": 6, "Two-wheelers": 2, "Buses": 0, "Trucks": 0, "Auto-rickshaws": None},
        usable_lanes=2,
    )
    assert out_missing["available"] is False
    assert out_missing["predicted_sec"] is None

    # 2. Loaded trained model -> valid prediction + uncertainty bounds
    svc = QueueClearanceService()
    ok = svc.predict_from_camera_observation(
        camera_available=True,
        is_stale=False,
        stopped_vehicle_count=10,
        total_vehicle_count=12,
        classes={"Cars": 6, "Two-wheelers": 2, "Buses": 1, "Trucks": 1, "Auto-rickshaws": None},
        usable_lanes=2,
        downstream_occupancy_pct=None,
    )
    assert ok["available"] is True
    assert ok["model_version"] == MODEL_VERSION
    assert ok["predicted_sec"] > 0
    assert ok["uncertainty_low_sec"] <= ok["predicted_sec"] <= ok["uncertainty_high_sec"]

    # 3. Stale camera observation -> unavailable
    stale = svc.predict_from_camera_observation(
        camera_available=True,
        is_stale=True,
        stopped_vehicle_count=10,
        total_vehicle_count=12,
        classes={"Cars": 6, "Two-wheelers": 2, "Buses": 1, "Trucks": 1},
        usable_lanes=2,
    )
    assert stale["available"] is False
    assert "stale" in stale["unavailable_reason"].lower()


def test_analytics_evaluation_endpoint_and_rbac(client: TestClient):
    r_drv = client.get("/api/v1/officers/ai-evaluation", headers={"Authorization": "Bearer tok-109"})
    assert r_drv.status_code == 403

    r_off = client.get("/api/v1/officers/ai-evaluation", headers={"Authorization": "Bearer tok-off"})
    assert r_off.status_code == 200
    data = r_off.json()
    assert data["available"] is True
    assert data["real_world_labels_available"] is False
    assert data["overall_test_metrics"]["lightgbm"]["mae_sec"] > 0
    assert data["splits"]["test_rows"] == 107
