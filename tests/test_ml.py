"""ML: dataset, model contract, fallback evaluator parity, demo scenarios, packaging."""

from __future__ import annotations

import gzip
import io
import json
import tarfile
from pathlib import Path

import numpy as np
import pytest
import xgboost as xgb

import train
from generate_dataset import generate
from package_model import ARCNAME, build_tarball
from shared import physics
from shared.artifacts import model_s3_key
from shared.constants import FEATURES, HOSPITAL_OFFLINE_PROB, MODEL_FILE, level_for
from shared.xgb_eval import XGBModel

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "src" / "shared" / "model" / MODEL_FILE
META = json.loads((ROOT / "src" / "shared" / "model" / "model_meta.json").read_text())
WARDS = json.loads((ROOT / "data" / "static" / "wards.json").read_text())["wards"]
HOSPITAL_WARDS = {
    h["ward_id"]
    for h in json.loads((ROOT / "data" / "static" / "hospitals.json").read_text())["hospitals"]
}


@pytest.fixture(scope="module")
def model() -> XGBModel:
    return XGBModel.load(MODEL_PATH)


def _predict(model: XGBModel, scenario: str) -> dict[str, float]:
    rows = [
        [physics.expected_features(w, physics.scenario_for(w["ward_id"], scenario))[f]
         for f in FEATURES]
        for w in WARDS
    ]  # fmt: skip
    return dict(zip([w["ward_id"] for w in WARDS], model.predict(rows), strict=True))


# ---------------------------------------------------------------- contract
def test_feature_order_is_shared() -> None:
    assert train.FEATURES == FEATURES  # train.py duplicates it for the SageMaker container
    assert META["features"] == list(FEATURES)


def test_model_quality_meets_bar() -> None:
    m = META["test_at_threshold"]
    assert m["auc"] >= 0.9
    assert m["recall"] >= 0.85  # recall-first threshold
    assert META["threshold"] < 0.5


def test_dataset_is_deterministic_and_balanced_enough() -> None:
    a, b = generate(WARDS, 20, seed=1), generate(WARDS, 20, seed=1)
    assert a.shape == (600, 1 + len(FEATURES))
    assert np.array_equal(a, b)
    big = generate(WARDS, 200, seed=3)
    assert 0.08 < big[:, 0].mean() < 0.4


# ---------------------------------------------------------------- fallback evaluator
def test_pure_python_evaluator_matches_xgboost(model: XGBModel) -> None:
    booster = xgb.Booster()
    booster.load_model(str(MODEL_PATH))
    rng = np.random.default_rng(0)
    X = rng.uniform(0, 1, (300, len(FEATURES))) * [250, 400, 1, 1, 1, 1, 1, 150, 10]
    expected = booster.predict(xgb.DMatrix(X))
    got = np.array(model.predict(X.tolist()))
    assert np.abs(got - expected).max() < 1e-6


def test_evaluator_handles_missing_and_rejects_bad_rows(model: XGBModel) -> None:
    row = [float("nan")] * len(FEATURES)
    assert 0.0 <= model.predict_one(row) <= 1.0
    with pytest.raises(ValueError):
        model.predict_one([1.0, 2.0])


def test_evaluator_rejects_other_objectives() -> None:
    doc = json.loads(MODEL_PATH.read_text())
    doc["learner"]["objective"]["name"] = "reg:squarederror"
    with pytest.raises(ValueError):
        XGBModel(doc)


# ---------------------------------------------------------------- demo behaviour
def test_clear_weather_is_all_low(model: XGBModel) -> None:
    assert {level_for(p) for p in _predict(model, "clear").values()} == {"LOW"}


def test_heavy_rain_hits_hotspots_not_high_ground(model: XGBModel) -> None:
    p = _predict(model, "heavy")
    assert p["BELLANDUR"] >= 0.8 and p["KORAMANGALA"] >= 0.8
    assert p["MALLESHWARAM"] < 0.35 and p["JAYANAGAR"] < 0.35


def test_cloudburst_cell_is_severe_and_knocks_out_a_hospital(model: XGBModel) -> None:
    p = _predict(model, "cloudburst")
    for ward in physics.CLOUDBURST_CELL:
        assert level_for(p[ward]) == "SEVERE", ward
    offline = {w for w in HOSPITAL_WARDS if p[w] > HOSPITAL_OFFLINE_PROB}
    assert offline and offline <= set(physics.CLOUDBURST_CELL)
    # most of the city must stay passable so rerouting is visible
    assert sum(level_for(v) == "SEVERE" for v in p.values()) <= 12


def test_scenario_targeting() -> None:
    assert physics.scenario_for("MALLESHWARAM", "cloudburst") == "moderate"
    assert physics.scenario_for("MALLESHWARAM", "cloudburst", ("MALLESHWARAM",)) == "cloudburst"
    assert physics.scenario_for("HEBBAL", "heavy", ("BELLANDUR",)) == "clear"
    assert physics.scenario_for("HEBBAL", "heavy") == "heavy"


# ---------------------------------------------------------------- packaging
def test_tarball_is_reproducible_and_sagemaker_shaped() -> None:
    data = MODEL_PATH.read_bytes()
    a, b = build_tarball(data), build_tarball(data)
    assert a == b
    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(a))) as tar:
        assert tar.getnames() == [ARCNAME]
        assert tar.extractfile(ARCNAME).read() == data


def test_model_key_is_content_addressed() -> None:
    key = model_s3_key(MODEL_PATH.read_bytes())
    assert key.startswith("models/flood-xgb-") and key.endswith("/model.tar.gz")
    assert model_s3_key(b"other") != key
