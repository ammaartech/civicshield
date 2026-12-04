"""Metrics and confusion-matrix plot for the flood classifier.

Library (used by train.py) and CLI: `python ml/evaluate.py` scores the committed
model (src/shared/model/flood_xgb.json) on a fresh synthetic hold-out set
generated with a different seed, prints the Bayes ceiling (the AUC of the true
labelling probability, the best any model can reach on this noisy data), and
redraws docs/img/confusion_matrix.png.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.metrics import (
    confusion_matrix,
    f1_score,
    fbeta_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "src" / "shared" / "model"
CM_PNG = ROOT / "docs" / "img" / "confusion_matrix.png"


def metrics_at(y: np.ndarray, p: np.ndarray, threshold: float) -> dict[str, float]:
    pred = (p >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {
        "threshold": round(float(threshold), 3),
        "auc": round(float(roc_auc_score(y, p)), 4),
        "recall": round(float(recall_score(y, pred)), 4),
        "precision": round(float(precision_score(y, pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y, pred)), 4),
        "f2": round(float(fbeta_score(y, pred, beta=2)), 4),
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp),
    }


def best_recall_threshold(y: np.ndarray, p: np.ndarray) -> float:
    """Threshold that maximises F2 (recall weighted 4x precision): missing a
    flood is worse than a false alarm."""
    grid = np.round(np.arange(0.05, 0.951, 0.01), 2)
    scores = [fbeta_score(y, (p >= t).astype(int), beta=2) for t in grid]
    return float(grid[int(np.argmax(scores))])


def plot_confusion(m: dict[str, float], path: Path = CM_PNG, title: str = "") -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cm = np.array([[m["tn"], m["fp"]], [m["fn"], m["tp"]]])
    fig, ax = plt.subplots(figsize=(4.6, 4.0), dpi=150)
    ax.imshow(cm, cmap="Blues")
    for (i, j), v in np.ndenumerate(cm):
        ax.text(j, i, f"{v:,}", ha="center", va="center",
                color="white" if v > cm.max() / 2 else "black", fontsize=12)  # fmt: skip
    ax.set_xticks([0, 1], ["no flood", "flood"])
    ax.set_yticks([0, 1], ["no flood", "flood"])
    ax.set_xlabel("predicted")
    ax.set_ylabel("actual")
    ax.set_title(
        title
        or f"Test set @ threshold {m['threshold']}\n"
        f"recall {m['recall']:.3f}  precision {m['precision']:.3f}  AUC {m['auc']:.3f}",
        fontsize=9,
    )
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    return path


def main() -> None:
    sys.path[:0] = [str(ROOT / "ml"), str(ROOT / "src")]
    from generate_dataset import WARDS, generate
    from shared.constants import FEATURES, MODEL_FILE
    from shared.physics import true_flood_prob
    from shared.xgb_eval import XGBModel

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scenarios", type=int, default=300)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    meta = json.loads((MODEL_DIR / "model_meta.json").read_text(encoding="utf-8"))
    wards = json.loads(WARDS.read_text(encoding="utf-8"))["wards"]
    data = generate(wards, args.scenarios, args.seed)
    model = XGBModel.load(MODEL_DIR / MODEL_FILE)
    p = np.array(model.predict(data[:, 1:].tolist()))
    y = data[:, 0].astype(int)
    m = metrics_at(y, p, meta["threshold"])
    truth = [true_flood_prob(**dict(zip(FEATURES, row, strict=True))) for row in data[:, 1:]]
    m["bayes_auc"] = round(float(roc_auc_score(y, truth)), 4)
    print(json.dumps(m, indent=2))
    print(f"saved {plot_confusion(m)}")


if __name__ == "__main__":
    main()
