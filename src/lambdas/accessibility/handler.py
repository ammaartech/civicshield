"""Step 4 of PredictCycle: hospital access per ward (Dijkstra, shared.routing)."""

from __future__ import annotations

from typing import Any

from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.metrics import MetricUnit

from shared.aws import env, static_doc
from shared.routing import accessibility, build_graph

logger = Logger()
metrics = Metrics()
_graph = None


@metrics.log_metrics
@logger.inject_lambda_context
def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    global _graph
    bucket = env("BUCKET")
    if _graph is None:
        _graph = build_graph(static_doc(bucket, "graph.json")["edges"])
    hospitals = static_doc(bucket, "hospitals.json")["hospitals"]
    ward_ids = event["features"]["ward_ids"]
    probs = dict(zip(ward_ids, event["model"]["probs"], strict=True))

    result = accessibility(ward_ids, _graph, hospitals, probs)
    cut_off = sum(w["access"] == "CUT_OFF" for w in result["wards"].values())
    metrics.add_metric(name="HospitalsOffline", unit=MetricUnit.Count,
                       value=len(result["hospitals_offline"]))  # fmt: skip
    metrics.add_metric(name="WardsCutOff", unit=MetricUnit.Count, value=cut_off)
    logger.info("access computed", extra={"offline": result["hospitals_offline"],
                                          "cut_off": cut_off})  # fmt: skip
    return result
