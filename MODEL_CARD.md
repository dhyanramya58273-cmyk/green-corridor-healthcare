# Model Card — Queue Clearance Prediction (`lgbm-queue-blr-v1.0.0`)

- **Model Version:** `lgbm-queue-blr-v1.0.0`
- **Training Script:** `ml/train_and_evaluate.py`
- **Artifacts:** `ml/artifacts/model_lgbm_v1.joblib`, `ml/artifacts/model_quantile_{q10,q50,q90}.joblib`
- **Runtime Service:** `backend/services/queue_clearance_service.py`

## Intended Use
- Estimates stopped-queue clearance time (seconds) at signalized Bengaluru approaches from Phase D camera detections (`Cars`, `Two-wheelers`, `Buses`, `Trucks`), configured `usable_lanes`, and optional `downstream_occupancy_pct`.
- **Advisory only:** Physical municipal traffic signal controllers are not connected.

## Model Architectures Compared
1. **Model A — Mathematical Baseline:** Analytical Indo-HCM headway & spillback formula (`mathematical_baseline_predict`).
2. **Model B — LightGBM Regression (Selected Point Estimator):** CPU-trained GBDT (`num_leaves=23`, `max_depth=6`, early stopping on Validation set; training duration `1.074s`).
3. **Model C — Quantile LightGBM (`q10`, `q50`, `q90`):** Estimates `[q10, q90]` prediction uncertainty bounds.

## Independent Test Set Performance (`107` SUMO-Simulated Rows, 6 Held-Out Runs)
| Metric | Mathematical Baseline | LightGBM (Model B) | Quantile q50 (Model C) |
| --- | ---: | ---: | ---: |
| MAE | `3.056 s` | `2.070 s` | `1.919 s` |
| RMSE | `4.768 s` | `3.751 s` | `3.755 s` |
| R² | `0.5464` | `0.7193` | `0.7186` |
| Median AE | `1.700 s` | `1.190 s` | `1.067 s` |
| Prediction Bias | `+0.917 s` | `-0.340 s` | `-0.636 s` |
| P90 Abs Error | `6.810 s` | `3.890 s` | `3.458 s` |

- **Quantile `[q10, q90]` Uncertainty:** `70.09%` raw empirical test coverage; after validation-only split-conformal calibration (`+0.835 s` margin computed on `val_df`), **`87.85%`** empirical test coverage with `5.753 s` mean interval width (non-crossing `q10 <= q50 <= q90` enforced).

## Limitations
- Trained and evaluated exclusively on **SUMO 1.28.0 simulated data** (`real_world_labels_available: false`); real-world Bengaluru field calibration has not been performed.
- `high` congestion test subset is small (`9` test rows).
- `Auto-rickshaws` are not supported by `yolo11n.pt` COCO weights and are excluded from inference inputs.
