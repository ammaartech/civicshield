"""Invoke the serverless endpoint once with all 30 wards (one batched CSV request),
check the answer against the local fallback model, and measure latency.

The first call after ~10+ idle minutes is a cold start; the following calls are
warm. Each invoke of a 30-row batch costs a tiny fraction of a cent.

Usage: py tasks.py invoke [-- --scenario cloudburst --repeat 5]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "ml")]

from shared import physics  # noqa: E402
from shared.constants import ENDPOINT_NAME, FEATURES, MODEL_FILE, level_for  # noqa: E402
from shared.xgb_eval import XGBModel  # noqa: E402

WARDS = ROOT / "data" / "static" / "wards.json"


def to_csv(rows: list[list[float]]) -> str:
    return "\n".join(",".join(f"{v:g}" for v in r) for r in rows)


def parse_predictions(body: str) -> list[float]:
    """The XGBoost container answers with comma- or newline-separated floats."""
    return [float(t) for t in body.replace(",", "\n").split() if t.strip()]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scenario", choices=list(physics.SCENARIOS), default="cloudburst")
    ap.add_argument("--repeat", type=int, default=1, help="extra warm calls to time")
    args = ap.parse_args()

    wards = json.loads(WARDS.read_text(encoding="utf-8"))["wards"]
    rows = [
        [physics.expected_features(w, physics.scenario_for(w["ward_id"], args.scenario))[f]
         for f in FEATURES]
        for w in wards
    ]  # fmt: skip
    body = to_csv(rows)
    rt = boto3.client("sagemaker-runtime")

    latencies: list[float] = []
    preds: list[float] = []
    for _ in range(1 + args.repeat):
        t0 = time.perf_counter()
        resp = rt.invoke_endpoint(
            EndpointName=ENDPOINT_NAME, ContentType="text/csv", Accept="text/csv", Body=body
        )
        preds = parse_predictions(resp["Body"].read().decode())
        latencies.append((time.perf_counter() - t0) * 1000)

    local = XGBModel.load(ROOT / "src" / "shared" / "model" / MODEL_FILE).predict(rows)
    max_diff = max(abs(a - b) for a, b in zip(preds, local, strict=True))
    print(f"{'ward':<16} {'P(flood)':>8}  level")
    for w, p in sorted(zip(wards, preds, strict=True), key=lambda t: -t[1]):
        print(f"{w['ward_id']:<16} {p:8.3f}  {level_for(p)}")
    summary = {
        "scenario": args.scenario,
        "predictions": len(preds),
        "max_abs_diff_vs_local_model": round(max_diff, 7),
        "first_call_ms": round(latencies[0]),
        "warm_median_ms": round(statistics.median(latencies[1:])) if args.repeat else None,
    }
    print(json.dumps(summary, indent=2))
    if len(preds) != len(wards) or max_diff > 1e-4:
        sys.exit("endpoint output does not match the local model")


if __name__ == "__main__":
    main()
