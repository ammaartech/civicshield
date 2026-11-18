"""Train the XGBoost flood classifier (binary:logistic).

Runs in two places with the same code:
  * locally:   python ml/train.py            (py tasks.py train)
  * SageMaker: script-mode entry point in the AWS XGBoost 1.7-1 container
               (ml/launch_training_job.py). Detected via SM_MODEL_DIR.

Split: stratified by label and grouped by storm (the 30 rows of one storm never
straddle train/test, so the test score is not inflated by near-duplicates).
Early stopping on the validation set. The decision threshold is tuned on the
validation set to maximise F2 (recall-weighted), because a missed flood costs
more than a false alarm.

Outputs (local run):
  src/shared/model/flood_xgb.json   model, committed: SageMaker + Lambda fallback
  src/shared/model/model_meta.json  threshold, metrics, versions
  docs/img/confusion_matrix.png
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np
import xgboost as xgb
from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parent.parent
IN_SAGEMAKER = "SM_MODEL_DIR" in os.environ
if not IN_SAGEMAKER:
    sys.path[:0] = [str(ROOT / "ml"), str(ROOT / "src")]

from evaluate import best_recall_threshold, metrics_at, plot_confusion  # noqa: E402

N_WARDS = 30
FEATURES = (  # must equal shared.constants.FEATURES (tests check); duplicated so the
    "rain_3h_mm",  # SageMaker container, which only gets ml/, can run this file.
    "rain_24h_mm",
    "soil_saturation",
    "elevation_norm",
    "lake_adjacent",
    "drain_capacity",
    "drain_blockage",
    "sensor_water_level_cm",
    "historical_flood_count",
)
HYPERPARAMETERS = (
    "max_depth",
    "eta",
    "subsample",
    "colsample_bytree",
    "min_child_weight",
    "num_round",
    "early_stopping",
)


def load_csv(path: Path) -> tuple[np.ndarray, np.ndarray]:
    with path.open(encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        assert tuple(header[1:]) == FEATURES, f"unexpected columns {header}"
        data = np.array([[float(v) for v in row] for row in reader])
    return data[:, 1:], data[:, 0].astype(int)


def split(y: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """~70/15/15 train/val/test, stratified, grouped by storm (rows are written
    storm by storm, N_WARDS rows each)."""
    groups = np.arange(len(y)) // N_WARDS
    idx = np.arange(len(y))
    outer = StratifiedGroupKFold(n_splits=7, shuffle=True, random_state=seed)
    rest, test = next(outer.split(idx, y, groups))
    inner = StratifiedGroupKFold(n_splits=6, shuffle=True, random_state=seed)
    tr, va = next(inner.split(rest, y[rest], groups[rest]))
    return rest[tr], rest[va], test


def train(
    X: np.ndarray, y: np.ndarray, hp: dict, seed: int
) -> tuple[xgb.Booster, dict[str, object]]:
    tr, va, te = split(y, seed)
    # No feature names on purpose: the SageMaker container builds an unnamed
    # DMatrix from CSV, and a named model would reject it.
    dtr, dva, dte = (xgb.DMatrix(X[i], label=y[i]) for i in (tr, va, te))
    params = {
        "objective": "binary:logistic",
        "eval_metric": ["logloss", "auc"],
        "tree_method": "hist",
        "max_depth": hp["max_depth"],
        "eta": hp["eta"],
        "subsample": hp["subsample"],
        "colsample_bytree": hp["colsample_bytree"],
        "min_child_weight": hp["min_child_weight"],
        "seed": seed,
        "nthread": 4,
    }
    booster = xgb.train(
        params,
        dtr,
        num_boost_round=hp["num_round"],
        evals=[(dtr, "train"), (dva, "validation")],
        early_stopping_rounds=hp["early_stopping"],
        verbose_eval=50,
    )
    # Keep only the trees up to the best iteration, so every consumer (SageMaker,
    # the pure-Python fallback) predicts with exactly the same ensemble.
    booster = booster[: booster.best_iteration + 1]

    p_va = booster.predict(dva)
    p_te = booster.predict(dte)
    threshold = best_recall_threshold(y[va], p_va)
    report = {
        "rows": {"train": len(tr), "validation": len(va), "test": len(te)},
        "flood_rate": round(float(y.mean()), 4),
        "trees": len(booster.get_dump()),
        "threshold": threshold,
        "test_at_threshold": metrics_at(y[te], p_te, threshold),
        "test_at_0_5": metrics_at(y[te], p_te, 0.5),
        "hyperparameters": hp,
    }
    return booster, report


def main() -> None:
    ap = argparse.ArgumentParser(description="Train the CivicShield flood classifier")
    ap.add_argument("--max_depth", type=int, default=4)
    ap.add_argument("--eta", type=float, default=0.08)
    ap.add_argument("--subsample", type=float, default=0.8)
    ap.add_argument("--colsample_bytree", type=float, default=0.9)
    ap.add_argument("--min_child_weight", type=float, default=5.0)
    ap.add_argument("--num_round", type=int, default=600)
    ap.add_argument("--early_stopping", type=int, default=30)
    ap.add_argument("--seed", type=int, default=42)
    default_train = os.environ.get("SM_CHANNEL_TRAIN", ROOT / "ml" / "output")
    default_model_dir = os.environ.get("SM_MODEL_DIR", ROOT / "src" / "shared" / "model")
    ap.add_argument("--train", type=Path, default=Path(default_train))
    ap.add_argument("--model-dir", type=Path, default=Path(default_model_dir))
    args = ap.parse_args()
    hp = {k: getattr(args, k) for k in HYPERPARAMETERS}

    X, y = load_csv(args.train / "dataset.csv")
    booster, report = train(X, y, hp, args.seed)
    report["xgboost_version"] = xgb.__version__
    report["trained_on"] = "sagemaker" if IN_SAGEMAKER else "local"
    report["features"] = list(FEATURES)

    args.model_dir.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(args.model_dir / "flood_xgb.json"))
    (args.model_dir / "model_meta.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in ("trees", "threshold", "test_at_threshold")}, indent=2))
    if not IN_SAGEMAKER:
        print(f"saved {plot_confusion(report['test_at_threshold'])}")


if __name__ == "__main__":
    main()
