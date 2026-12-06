"""
Phase E — Leakage-Free Queue Clearance Model Training & Evaluation
Green Corridor (Healthcare) — Bengaluru

Trains and evaluates on the same independent group-held-out test set:
  - Model A: Mathematical Queue Clearance Baseline (Indo-HCM)
  - Model B: LightGBM Regression Model
  - Model C: Quantile LightGBM (q10, q50, q90) for prediction uncertainty

Outputs:
  - ml/artifacts/model_lgbm_v1.joblib
  - ml/artifacts/model_quantile_{q10,q50,q90}.joblib
  - ml/artifacts/model_metadata.json
  - ml/artifacts/evaluation_report.json
  - ml/artifacts/plots/{actual_vs_predicted,error_distribution,model_comparison,feature_importance}.png
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import lightgbm as lgb
import matplotlib
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, median_absolute_error, r2_score
from sklearn.model_selection import GroupShuffleSplit

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ml.feature_schema import (  # noqa: E402
    FEATURE_COLUMNS,
    GROUP_COLUMN,
    MODEL_VERSION,
    TARGET_COLUMN,
)
from ml.validate_dataset import assert_no_group_leakage, validate_and_clean_dataset  # noqa: E402

DEFAULT_DATASET_PATH = ROOT_DIR / "ml" / "datasets" / "sumo_queue_clearance.csv"
ARTIFACTS_DIR = ROOT_DIR / "ml" / "artifacts"
PLOTS_DIR = ARTIFACTS_DIR / "plots"


def mathematical_baseline_predict(df: pd.DataFrame) -> np.ndarray:
    """
    Model A: Calibrated Indo-HCM analytical queue clearance baseline.
    Handles missing downstream occupancy honestly (neutral 1.0x factor when NaN).
    """
    preds: List[float] = []
    for _, row in df.iterrows():
        stopped = max(0.0, float(row["stopped_vehicle_count"]))
        heavy = max(0.0, float(row["bus_count"]) + float(row["truck_count"]))
        motos = max(0.0, float(row["motorcycle_count"]))
        cars = max(0.0, stopped - heavy - motos)
        lanes = max(1.0, float(row["usable_lanes"]))

        # Effective discharge time (motorcycles filter faster than cars; heavy vehicles slower)
        base_sec = (cars * 2.0 + motos * 1.1 + heavy * 4.2) / lanes + 2.5

        ds = row.get("downstream_occupancy_pct")
        if ds is not None and not pd.isna(ds) and float(ds) > 65.0:
            spill = 1.0 + ((float(ds) - 65.0) / 35.0) * 0.65
        else:
            spill = 1.0

        preds.append(round(max(1.0, base_sec * spill), 3))
    return np.array(preds, dtype=float)


def compute_regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, Any]:
    if len(y_true) == 0:
        return {"count": 0}
    err = y_pred - y_true
    abs_err = np.abs(err)
    return {
        "count": int(len(y_true)),
        "mae_sec": round(float(mean_absolute_error(y_true, y_pred)), 3),
        "rmse_sec": round(float(np.sqrt(mean_squared_error(y_true, y_pred))), 3),
        "r2": round(float(r2_score(y_true, y_pred)) if len(y_true) > 1 else 0.0, 4),
        "median_abs_error_sec": round(float(median_absolute_error(y_true, y_pred)), 3),
        "prediction_bias_sec": round(float(np.mean(err)), 3),
        "p90_abs_error_sec": round(float(np.percentile(abs_err, 90)), 3),
    }


def _subgroup_metrics(
    test_df: pd.DataFrame, y_true: np.ndarray, preds_map: Dict[str, np.ndarray]
) -> Dict[str, Dict[str, Any]]:
    subgroups: Dict[str, pd.Series] = {}
    if "congestion_level" in test_df.columns:
        for lvl in ["low", "medium", "high"]:
            mask = test_df["congestion_level"] == lvl
            if mask.any():
                subgroups[f"congestion_{lvl}"] = mask

    q_cnt = test_df["stopped_vehicle_count"]
    for label, mask in [
        ("queue_1_to_5", (q_cnt >= 1) & (q_cnt <= 5)),
        ("queue_6_to_15", (q_cnt >= 6) & (q_cnt <= 15)),
        ("queue_16_plus", q_cnt >= 16),
    ]:
        if mask.any():
            subgroups[label] = mask

    out: Dict[str, Dict[str, Any]] = {}
    for sg_name, mask in subgroups.items():
        m_arr = mask.values
        out[sg_name] = {
            model_key: compute_regression_metrics(y_true[m_arr], preds[m_arr])
            for model_key, preds in preds_map.items()
        }
    return out


def _generate_plots(
    *,
    y_true: np.ndarray,
    preds_base: np.ndarray,
    preds_lgb: np.ndarray,
    model_lgb: lgb.LGBMRegressor,
    metrics_base: Dict[str, Any],
    metrics_lgb: Dict[str, Any],
    plots_dir: Path,
) -> List[str]:
    plots_dir.mkdir(parents=True, exist_ok=True)
    saved: List[str] = []

    # 1. Actual vs Predicted
    fig, ax = plt.subplots(figsize=(6.5, 5))
    ax.scatter(y_true, preds_base, alpha=0.45, label="Mathematical Baseline", color="#64748b", s=24)
    ax.scatter(y_true, preds_lgb, alpha=0.65, label="LightGBM", color="#00875A", s=28)
    lim = max(float(np.max(y_true)), float(np.max(preds_lgb)), 30.0) * 1.05
    ax.plot([0, lim], [0, lim], "k--", lw=1.2, label="Ideal (y = x)")
    ax.set_xlabel("Actual Queue Clearance (s)")
    ax.set_ylabel("Predicted Queue Clearance (s)")
    ax.set_title("Actual vs Predicted Queue Clearance (Independent Test Set)")
    ax.legend()
    ax.grid(alpha=0.25)
    p1 = plots_dir / "actual_vs_predicted.png"
    fig.tight_layout()
    fig.savefig(p1, dpi=140)
    plt.close(fig)
    saved.append(p1.name)

    # 2. Error Distribution
    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    ax.hist(preds_base - y_true, bins=24, alpha=0.5, label="Baseline Error", color="#64748b")
    ax.hist(preds_lgb - y_true, bins=24, alpha=0.65, label="LightGBM Error", color="#00875A")
    ax.axvline(0.0, color="black", linestyle="--", lw=1)
    ax.set_xlabel("Prediction Error: Predicted - Actual (s)")
    ax.set_ylabel("Count")
    ax.set_title("Prediction Error Distribution")
    ax.legend()
    ax.grid(alpha=0.25)
    p2 = plots_dir / "error_distribution.png"
    fig.tight_layout()
    fig.savefig(p2, dpi=140)
    plt.close(fig)
    saved.append(p2.name)

    # 3. Baseline vs LightGBM Comparison
    fig, ax = plt.subplots(figsize=(6.0, 4.2))
    labels = ["MAE (s)", "RMSE (s)", "Median AE (s)", "P90 AE (s)"]
    b_vals = [
        metrics_base["mae_sec"],
        metrics_base["rmse_sec"],
        metrics_base["median_abs_error_sec"],
        metrics_base["p90_abs_error_sec"],
    ]
    l_vals = [
        metrics_lgb["mae_sec"],
        metrics_lgb["rmse_sec"],
        metrics_lgb["median_abs_error_sec"],
        metrics_lgb["p90_abs_error_sec"],
    ]
    x = np.arange(len(labels))
    w = 0.34
    ax.bar(x - w / 2, b_vals, w, label="Mathematical Baseline", color="#64748b")
    ax.bar(x + w / 2, l_vals, w, label="LightGBM", color="#00875A")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Seconds (lower is better)")
    ax.set_title("Baseline vs LightGBM Error Comparison")
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    p3 = plots_dir / "model_comparison.png"
    fig.tight_layout()
    fig.savefig(p3, dpi=140)
    plt.close(fig)
    saved.append(p3.name)

    # 4. Feature Importance
    fig, ax = plt.subplots(figsize=(6.8, 4.8))
    importances = model_lgb.feature_importances_
    order = np.argsort(importances)
    ax.barh([FEATURE_COLUMNS[i] for i in order], importances[order], color="#00875A")
    ax.set_xlabel("Split Importance")
    ax.set_title("LightGBM Feature Importance")
    ax.grid(axis="x", alpha=0.25)
    p4 = plots_dir / "feature_importance.png"
    fig.tight_layout()
    fig.savefig(p4, dpi=140)
    plt.close(fig)
    saved.append(p4.name)

    return saved


def train_and_evaluate(
    dataset_path: Path = DEFAULT_DATASET_PATH,
    artifacts_dir: Path = ARTIFACTS_DIR,
    seed: int = 42,
) -> Dict[str, Any]:
    t_start = time.perf_counter()
    raw_df = pd.read_csv(dataset_path)
    df, audit = validate_and_clean_dataset(raw_df)
    if not audit.valid:
        raise ValueError(f"Dataset validation failed: {audit.errors}")

    # Strict GroupShuffleSplit by simulation_run_id (Train 70% / Val 15% / Test 15%)
    gss_test = GroupShuffleSplit(n_splits=1, test_size=0.15, random_state=seed)
    trainval_idx, test_idx = next(gss_test.split(df, df[TARGET_COLUMN], groups=df[GROUP_COLUMN]))
    trainval_df = df.iloc[trainval_idx].reset_index(drop=True)
    test_df = df.iloc[test_idx].reset_index(drop=True)

    gss_val = GroupShuffleSplit(n_splits=1, test_size=0.1765, random_state=seed)
    train_idx, val_idx = next(
        gss_val.split(trainval_df, trainval_df[TARGET_COLUMN], groups=trainval_df[GROUP_COLUMN])
    )
    train_df = trainval_df.iloc[train_idx].reset_index(drop=True)
    val_df = trainval_df.iloc[val_idx].reset_index(drop=True)

    assert_no_group_leakage(train_df, val_df, test_df)

    X_train, y_train = train_df[FEATURE_COLUMNS], train_df[TARGET_COLUMN].values
    X_val, y_val = val_df[FEATURE_COLUMNS], val_df[TARGET_COLUMN].values
    X_test, y_test = test_df[FEATURE_COLUMNS], test_df[TARGET_COLUMN].values

    # Model A: Mathematical Baseline
    preds_base = mathematical_baseline_predict(test_df)
    metrics_base = compute_regression_metrics(y_test, preds_base)

    # Model B: LightGBM Regression (CPU-friendly, early stopping on Validation set only)
    model_lgb = lgb.LGBMRegressor(
        objective="regression",
        n_estimators=400,
        learning_rate=0.05,
        num_leaves=23,
        max_depth=6,
        min_child_samples=10,
        subsample=0.85,
        colsample_bytree=0.85,
        random_state=seed,
        n_jobs=4,
        verbose=-1,
    )
    model_lgb.fit(
        X_train,
        y_train,
        eval_set=[(X_val, y_val)],
        callbacks=[lgb.early_stopping(30, verbose=False)],
    )
    preds_lgb = np.clip(model_lgb.predict(X_test), 0.5, 180.0)
    metrics_lgb = compute_regression_metrics(y_test, preds_lgb)

    # Model C: Quantile LightGBM (q10, q50, q90) for prediction uncertainty
    quantile_models: Dict[str, lgb.LGBMRegressor] = {}
    quantile_preds: Dict[str, np.ndarray] = {}
    for alpha, qname in [(0.10, "q10"), (0.50, "q50"), (0.90, "q90")]:
        qm = lgb.LGBMRegressor(
            objective="quantile",
            alpha=alpha,
            n_estimators=400,
            learning_rate=0.04,
            num_leaves=23,
            max_depth=6,
            min_child_samples=10,
            random_state=seed,
            n_jobs=4,
            verbose=-1,
        )
        qm.fit(
            X_train,
            y_train,
            eval_set=[(X_val, y_val)],
            callbacks=[lgb.early_stopping(30, verbose=False)],
        )
        quantile_models[qname] = qm
        quantile_preds[qname] = np.clip(qm.predict(X_test), 0.5, 180.0)

    # Validation-only split-conformal calibration (never uses test set!)
    val_q10 = np.clip(quantile_models["q10"].predict(X_val), 0.5, 180.0)
    val_q50 = np.clip(quantile_models["q50"].predict(X_val), 0.5, 180.0)
    val_q90 = np.clip(quantile_models["q90"].predict(X_val), 0.5, 180.0)
    val_lo = np.minimum(val_q10, val_q50)
    val_hi = np.maximum(val_q90, val_q50)
    val_scores = np.maximum(val_lo - y_val, y_val - val_hi)
    n_val = max(1, len(y_val))
    conformal_q_level = min(1.0, 0.80 * (1.0 + 1.0 / n_val))
    conformal_margin_sec = round(max(0.0, float(np.quantile(val_scores, conformal_q_level))), 3)

    # Enforce non-crossing quantiles on test set + apply validation-calibrated margin
    q50 = np.clip(quantile_preds["q50"], 0.5, 180.0)
    q10_raw = np.minimum(quantile_preds["q10"], q50)
    q90_raw = np.maximum(quantile_preds["q90"], q50)
    q10 = np.clip(q10_raw - conformal_margin_sec, 0.5, 180.0)
    q90 = np.clip(q90_raw + conformal_margin_sec, 0.5, 180.0)

    raw_coverage = float(np.mean((y_test >= q10_raw) & (y_test <= q90_raw)) * 100.0)
    coverage = float(np.mean((y_test >= q10) & (y_test <= q90)) * 100.0)
    mean_width = float(np.mean(q90 - q10))
    metrics_q50 = compute_regression_metrics(y_test, q50)
    metrics_q50["raw_interval_coverage_pct"] = round(raw_coverage, 2)
    metrics_q50["interval_coverage_pct"] = round(coverage, 2)
    metrics_q50["conformal_margin_sec"] = conformal_margin_sec
    metrics_q50["mean_interval_width_sec"] = round(mean_width, 3)

    # Subgroup evaluations
    subgroups = _subgroup_metrics(
        test_df,
        y_test,
        {
            "mathematical_baseline": preds_base,
            "lightgbm": preds_lgb,
            "quantile_q50": quantile_preds["q50"],
        },
    )

    # Save artifacts
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(model_lgb, artifacts_dir / "model_lgbm_v1.joblib")
    for qname, qm in quantile_models.items():
        joblib.dump(qm, artifacts_dir / f"model_quantile_{qname}.joblib")

    plot_files = _generate_plots(
        y_true=y_test,
        preds_base=preds_base,
        preds_lgb=preds_lgb,
        model_lgb=model_lgb,
        metrics_base=metrics_base,
        metrics_lgb=metrics_lgb,
        plots_dir=artifacts_dir / "plots",
    )

    training_duration_sec = round(time.perf_counter() - t_start, 3)

    feature_importance = {
        col: int(imp)
        for col, imp in sorted(
            zip(FEATURE_COLUMNS, model_lgb.feature_importances_),
            key=lambda x: x[1],
            reverse=True,
        )
    }

    # Up to 60 sample points for UI Actual vs Predicted visualization
    sample_step = max(1, len(y_test) // 60)
    chart_samples = [
        {
            "actual": round(float(y_test[i]), 2),
            "predicted": round(float(preds_lgb[i]), 2),
            "baseline": round(float(preds_base[i]), 2),
            "q10": round(float(q10[i]), 2),
            "q90": round(float(q90[i]), 2),
        }
        for i in range(0, len(y_test), sample_step)
    ][:60]

    metadata = {
        "model_version": MODEL_VERSION,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "training_duration_sec": training_duration_sec,
        "random_seed": seed,
        "split_methodology": "GroupShuffleSplit by simulation_run_id (70% train / 15% val / 15% test)",
        "feature_columns": FEATURE_COLUMNS,
        "target_column": TARGET_COLUMN,
        "dataset_source": "SUMO 1.28.0 microscopic simulation (Bengaluru-calibrated multi-lane scenarios)",
        "real_world_labels_available": False,
        "conformal_margin_sec": conformal_margin_sec,
        "selected_model": "lightgbm" if metrics_lgb["mae_sec"] <= metrics_base["mae_sec"] else "mathematical_baseline",
    }
    (artifacts_dir / "model_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    evaluation_report = {
        "model_version": MODEL_VERSION,
        "evaluated_at": metadata["trained_at"],
        "training_duration_sec": training_duration_sec,
        "dataset_source": metadata["dataset_source"],
        "real_world_labels_available": False,
        "dataset_audit": asdict(audit),
        "splits": {
            "train_rows": int(len(train_df)),
            "train_groups": int(train_df[GROUP_COLUMN].nunique()),
            "val_rows": int(len(val_df)),
            "val_groups": int(val_df[GROUP_COLUMN].nunique()),
            "test_rows": int(len(test_df)),
            "test_groups": int(test_df[GROUP_COLUMN].nunique()),
        },
        "overall_test_metrics": {
            "mathematical_baseline": metrics_base,
            "lightgbm": metrics_lgb,
            "quantile_lgbm": metrics_q50,
        },
        "subgroup_test_metrics": subgroups,
        "feature_importance": feature_importance,
        "plots": plot_files,
        "chart_samples": chart_samples,
    }
    (artifacts_dir / "evaluation_report.json").write_text(
        json.dumps(evaluation_report, indent=2), encoding="utf-8"
    )
    return evaluation_report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train & evaluate queue clearance models")
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET_PATH))
    parser.add_argument("--artifacts", default=str(ARTIFACTS_DIR))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    rep = train_and_evaluate(Path(args.dataset), Path(args.artifacts), seed=args.seed)
    print(json.dumps(rep["overall_test_metrics"], indent=2))
