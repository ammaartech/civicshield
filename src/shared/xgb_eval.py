"""Pure-Python evaluator for an XGBoost `binary:logistic` model saved as JSON.

Used by the `invoke_model` Lambda as a fallback when the SageMaker endpoint fails,
so the live demo keeps working. It reads the exact same model file that is packed
into model.tar.gz for SageMaker, and tests/test_xgb_eval.py proves its output
matches xgboost to 1e-6. No numpy/xgboost needed: those would add ~100 MB to the
layer, whereas 30 rows x a few hundred shallow trees take a few milliseconds here.

Supports what ml/train.py produces: gbtree, numeric splits, binary:logistic.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any


class _Tree:
    __slots__ = ("left", "right", "feature", "cond", "default_left")

    def __init__(self, raw: dict[str, Any]) -> None:
        self.left: list[int] = raw["left_children"]
        self.right: list[int] = raw["right_children"]
        self.feature: list[int] = raw["split_indices"]
        self.cond: list[float] = raw["split_conditions"]  # leaf value at leaves
        self.default_left: list[int] = raw["default_left"]

    def leaf(self, row: Sequence[float]) -> float:
        node = 0
        left, right, feature, cond = self.left, self.right, self.feature, self.cond
        while left[node] != -1:
            x = row[feature[node]]
            if x is None or x != x:  # missing value (None or NaN)
                node = left[node] if self.default_left[node] else right[node]
            elif x < cond[node]:
                node = left[node]
            else:
                node = right[node]
        return cond[node]


class XGBModel:
    def __init__(self, doc: dict[str, Any]) -> None:
        learner = doc["learner"]
        objective = learner["objective"]["name"]
        if objective != "binary:logistic":
            raise ValueError(f"unsupported objective {objective!r}")
        booster = learner["gradient_booster"]
        if booster["name"] != "gbtree":
            raise ValueError(f"unsupported booster {booster['name']!r}")
        self.trees = [_Tree(t) for t in booster["model"]["trees"]]
        self.num_features = int(learner["learner_model_param"]["num_feature"])
        base_score = float(learner["learner_model_param"]["base_score"])
        self.base_margin = math.log(base_score / (1.0 - base_score))

    @classmethod
    def load(cls, path: str | Path) -> XGBModel:
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def predict_one(self, row: Sequence[float]) -> float:
        if len(row) != self.num_features:
            raise ValueError(f"expected {self.num_features} features, got {len(row)}")
        margin = self.base_margin + sum(t.leaf(row) for t in self.trees)
        return 1.0 / (1.0 + math.exp(-margin))

    def predict(self, rows: Sequence[Sequence[float]]) -> list[float]:
        return [self.predict_one(r) for r in rows]
