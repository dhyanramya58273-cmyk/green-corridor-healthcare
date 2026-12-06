"""
Phase E — Dataset Validation & Leakage Audit
Green Corridor (Healthcare) — Bengaluru

Audits datasets before training for:
- Required schema & prediction-time feature availability
- Missing/invalid values (distinguishing allowed optional NaNs from invalid nulls)
- Duplicate observations
- Unrealistic traffic conditions or impossible target labels (<= 0 or > 180s)
- Dataset imbalance across congestion levels and lane configurations
- Group/session leakage verification
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from .feature_schema import FEATURE_BOUNDS, FEATURE_COLUMNS, GROUP_COLUMN, TARGET_COLUMN

OPTIONAL_NULLABLE_FEATURES = {"downstream_occupancy_pct", "prev_cycle_discharge_vps"}


@dataclass
class DatasetAuditReport:
    valid: bool
    total_rows: int
    unique_groups: int
    duplicate_rows_removed: int
    invalid_rows_removed: int
    congestion_counts: Dict[str, int] = field(default_factory=dict)
    lane_counts: Dict[int, int] = field(default_factory=dict)
    missing_rates: Dict[str, float] = field(default_factory=dict)
    target_stats: Dict[str, float] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


def validate_and_clean_dataset(df: pd.DataFrame) -> tuple[pd.DataFrame, DatasetAuditReport]:
    errors: List[str] = []
    warnings: List[str] = []

    required = set(FEATURE_COLUMNS) | {TARGET_COLUMN, GROUP_COLUMN}
    missing_cols = sorted(required - set(df.columns))
    if missing_cols:
        errors.append(f"Missing required columns: {missing_cols}")
        return df.iloc[0:0].copy(), DatasetAuditReport(
            valid=False,
            total_rows=0,
            unique_groups=0,
            duplicate_rows_removed=0,
            invalid_rows_removed=0,
            errors=errors,
        )

    cleaned = df.copy()
    initial_n = len(cleaned)

    # 1. Remove exact duplicate observations
    cleaned = cleaned.drop_duplicates().reset_index(drop=True)
    dup_removed = initial_n - len(cleaned)
    if dup_removed > 0:
        warnings.append(f"Removed {dup_removed} exact duplicate rows")

    # 2. Remove rows with invalid/missing target or non-optional features
    valid_mask = cleaned[TARGET_COLUMN].notna() & (cleaned[TARGET_COLUMN] > 0.0) & (cleaned[TARGET_COLUMN] <= 180.0)
    valid_mask &= cleaned[GROUP_COLUMN].notna()

    for col in FEATURE_COLUMNS:
        lo, hi = FEATURE_BOUNDS[col]
        if col in OPTIONAL_NULLABLE_FEATURES:
            col_ok = cleaned[col].isna() | ((cleaned[col] >= lo) & (cleaned[col] <= hi))
        else:
            col_ok = cleaned[col].notna() & (cleaned[col] >= lo) & (cleaned[col] <= hi)
        valid_mask &= col_ok

    # Enforce total >= stopped
    valid_mask &= cleaned["total_vehicle_count"] >= cleaned["stopped_vehicle_count"]

    inv_removed = int((~valid_mask).sum())
    cleaned = cleaned.loc[valid_mask].reset_index(drop=True)
    if inv_removed > 0:
        warnings.append(f"Removed {inv_removed} invalid or out-of-range rows")

    if len(cleaned) < 30:
        errors.append(f"Insufficient valid rows ({len(cleaned)} < 30)")

    # 3. Balance & missing-rate stats
    missing_rates = {
        col: round(float(cleaned[col].isna().mean()), 4)
        for col in FEATURE_COLUMNS
        if cleaned[col].isna().any()
    }

    cong_counts: Dict[str, int] = {}
    if "congestion_level" in cleaned.columns:
        cong_counts = {str(k): int(v) for k, v in cleaned["congestion_level"].value_counts().to_dict().items()}
        if len(cong_counts) < 2:
            warnings.append("Dataset has limited congestion-level diversity")

    lane_counts = {int(k): int(v) for k, v in cleaned["usable_lanes"].value_counts().to_dict().items()}

    y = cleaned[TARGET_COLUMN]
    target_stats = (
        {
            "mean": round(float(y.mean()), 2),
            "std": round(float(y.std()), 2),
            "min": round(float(y.min()), 2),
            "p50": round(float(y.median()), 2),
            "p90": round(float(np.percentile(y, 90)), 2),
            "max": round(float(y.max()), 2),
        }
        if len(y) > 0
        else {}
    )

    report = DatasetAuditReport(
        valid=len(errors) == 0,
        total_rows=len(cleaned),
        unique_groups=int(cleaned[GROUP_COLUMN].nunique()),
        duplicate_rows_removed=dup_removed,
        invalid_rows_removed=inv_removed,
        congestion_counts=cong_counts,
        lane_counts=lane_counts,
        missing_rates=missing_rates,
        target_stats=target_stats,
        warnings=warnings,
        errors=errors,
    )
    return cleaned, report


def assert_no_group_leakage(
    train_df: pd.DataFrame, val_df: pd.DataFrame, test_df: pd.DataFrame
) -> None:
    g_tr = set(train_df[GROUP_COLUMN].unique())
    g_va = set(val_df[GROUP_COLUMN].unique())
    g_te = set(test_df[GROUP_COLUMN].unique())
    if (g_tr & g_va) or (g_tr & g_te) or (g_va & g_te):
        raise AssertionError("Group leakage detected across train/val/test splits!")
