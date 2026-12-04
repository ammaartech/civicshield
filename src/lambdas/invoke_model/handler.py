"""Step 3 of PredictCycle: P(flood) for all 30 wards in ONE batched request to the
SageMaker Serverless endpoint.

Cold starts: logged as cold when the call takes longer than COLD_THRESHOLD_MS
(warm calls are ~100-200 ms; a serverless cold start is seconds), and as a
CloudWatch metric, so cold vs warm latency is visible per cycle.

Warm-up: {"warm": true} sends one dry-weather row and returns, so the dashboard
(on unlock / simulate) and the demo-week keep-warm schedule can wake the
serverless container before a cycle needs it. It never falls back.

Fallback (CLAUDE.md 6.6): if the endpoint errors or times out, the same model
file is evaluated in pure Python from the shared layer. That is logged loudly
(ERROR + metric ModelFallbackUsed) because it means the endpoint is unhealthy.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.metrics import MetricUnit
from botocore.config import Config

import shared
from shared.aws import client, env
from shared.constants import MODEL_FILE
from shared.xgb_eval import XGBModel

logger = Logger()
metrics = Metrics()

COLD_THRESHOLD_MS = 1500
# Serverless cold start can take several seconds; stay inside the 60 s task timeout.
RUNTIME_CONFIG = Config(read_timeout=45, connect_timeout=3, retries={"max_attempts": 2})
_local_model: XGBModel | None = None


def local_model() -> XGBModel:
    global _local_model
    if _local_model is None:
        _local_model = XGBModel.load(Path(shared.__file__).parent / "model" / MODEL_FILE)
    return _local_model


def parse_predictions(body: str) -> list[float]:
    """The XGBoost container returns comma- or newline-separated floats."""
    return [float(t) for t in body.replace(",", "\n").split() if t.strip()]


def from_endpoint(csv_body: str, expected: int) -> tuple[list[float], float]:
    t0 = time.perf_counter()
    resp = client("sagemaker-runtime", config=RUNTIME_CONFIG).invoke_endpoint(
        EndpointName=env("ENDPOINT_NAME"),
        ContentType="text/csv",
        Accept="text/csv",
        Body=csv_body.encode(),
    )
    probs = parse_predictions(resp["Body"].read().decode())
    latency = (time.perf_counter() - t0) * 1000
    if len(probs) != expected:
        raise RuntimeError(f"endpoint returned {len(probs)} predictions, expected {expected}")
    return probs, latency


# One plausible dry-weather row (FEATURES order) for warm-up pings.
WARM_ROW = "0,0,0.2,0.5,0,0.5,0.25,0,1"


def warm() -> dict[str, Any]:
    probs, latency = from_endpoint(WARM_ROW, 1)
    cold = latency > COLD_THRESHOLD_MS
    metrics.add_metric(name="ModelWarmups", unit=MetricUnit.Count, value=1)
    logger.info("endpoint warm-up", extra={"latency_ms": round(latency), "cold_start": cold})
    return {"warmed": True, "latency_ms": round(latency), "cold_start": cold}


@metrics.log_metrics
@logger.inject_lambda_context
def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    if event.get("warm"):
        return warm()
    features = event["features"]
    rows, csv_body = features["rows"], features["csv"]
    try:
        probs, latency = from_endpoint(csv_body, len(rows))
        cold = latency > COLD_THRESHOLD_MS
        source = "sagemaker-serverless"
        metrics.add_metric(name="ModelLatencyMs", unit=MetricUnit.Milliseconds, value=latency)
        metrics.add_metric(
            name="ModelColdStarts" if cold else "ModelWarmCalls", unit=MetricUnit.Count, value=1
        )
        logger.info("endpoint ok", extra={"latency_ms": round(latency), "cold_start": cold})
    except Exception:
        logger.exception("ENDPOINT FAILED - USING LOCAL FALLBACK MODEL")
        metrics.add_metric(name="ModelFallbackUsed", unit=MetricUnit.Count, value=1)
        t0 = time.perf_counter()
        probs = local_model().predict(rows)
        latency, cold, source = (time.perf_counter() - t0) * 1000, False, "local-fallback"

    return {
        "probs": [round(p, 4) for p in probs],
        "source": source,
        "latency_ms": round(latency),
        "cold_start": cold,
    }
