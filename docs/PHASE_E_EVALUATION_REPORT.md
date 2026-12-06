# Phase E — Queue Clearance Model Evaluation Report

Generated from `ml/artifacts/evaluation_report.json` (`model_version: lgbm-queue-blr-v1.0.0`).

## 1. Dataset & Split Summary
- **Source:** Eclipse SUMO 1.28.0 microscopic simulation (`ml/datasets/sumo_queue_clearance.csv`)
- **Real-world field labels available:** `false` (no real-world clearance times fabricated)
- **Validated samples:** `656` across `36` independent simulation runs
- **Splits (`GroupShuffleSplit` by `simulation_run_id`, `seed=42`):**
  - Train: `439` rows (`24` runs)
  - Validation: `110` rows (`6` runs)
  - Independent Test: `107` rows (`6` runs)

## 2. Overall Held-Out Test Results (`n = 107`)
- **Mathematical Baseline:** `MAE = 3.056 s`, `RMSE = 4.768 s`, `R² = 0.5464`, `Median AE = 1.700 s`, `Bias = +0.917 s`, `P90 AE = 6.810 s`
- **LightGBM Regression:** `MAE = 2.070 s`, `RMSE = 3.751 s`, `R² = 0.7193`, `Median AE = 1.190 s`, `Bias = -0.340 s`, `P90 AE = 3.890 s`
- **Quantile LightGBM (`q50` + `[q10, q90]`):** `MAE = 1.919 s`, `RMSE = 3.755 s`, `R² = 0.7186`, `Median AE = 1.067 s`, `Bias = -0.636 s`, `P90 AE = 3.458 s`, `Coverage = 70.09%`, `Mean Width = 4.083 s`

## 3. Subgroup Breakdown (Test Set)
- **Low Congestion (`n = 36`):** Baseline `MAE = 2.068 s` (`R² = 0.3364`) vs LightGBM `MAE = 1.759 s` (`R² = 0.5284`)
- **Medium Congestion (`n = 62`):** Baseline `MAE = 3.170 s` (`R² = 0.0876`) vs LightGBM `MAE = 1.936 s` (`R² = 0.5379`)
- **High Congestion (`n = 9`):** Baseline `MAE = 6.222 s` (`R² = 0.1402`) vs LightGBM `MAE = 4.239 s` (`R² = 0.2675`, small sample size noted)

## 4. Plots
Saved in `ml/artifacts/plots/`:
- `actual_vs_predicted.png`
- `error_distribution.png`
- `model_comparison.png`
- `feature_importance.png`
