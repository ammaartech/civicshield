"""Publish one round of simulated sensor readings to AWS IoT Core.

Software-only stand-in for 30 field sensors (no hardware needed). Readings go
to `civicshield/sensors/<WARD>`, which is exactly the path a real device would use,
so they flow through the same IoT rule -> ingest_sensor -> S3.

Event: {"scenario": "clear|moderate|heavy|cloudburst", "wards": ["BELLANDUR", ...]?}
A cloudburst without `wards` hits the south-east cell and gives the rest of the
city moderate rain (shared.physics.scenario_for).
"""

from __future__ import annotations

import json
import random
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.metrics import MetricUnit

from shared import physics
from shared.aws import client, env, static_doc

logger = Logger()
metrics = Metrics()
TOPIC = "civicshield/sensors/{ward}"
PUBLISH_THREADS = 10  # 30 publishes in ~3 round trips instead of 30
_iot_data = None


def iot_data() -> Any:
    """iot-data needs the account's ATS endpoint; look it up once per container."""
    global _iot_data
    if _iot_data is None:
        endpoint = client("iot").describe_endpoint(endpointType="iot:Data-ATS")["endpointAddress"]
        _iot_data = client("iot-data", endpoint_url=f"https://{endpoint}")
    return _iot_data


def readings(
    wards: list[dict[str, Any]], scenario: str, targets: tuple[str, ...] | None, seed: int | None
) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    out = []
    for w in wards:
        actual = physics.scenario_for(w["ward_id"], scenario, targets)
        f = physics.expected_features(w, actual)
        jitter = rng.uniform(0.92, 1.08)  # sensors are never perfectly consistent
        out.append({
            "ward_id": w["ward_id"],
            "device_id": f"sim-{w['ward_id'].lower()}",
            "scenario": actual,
            "water_level_cm": round(f["sensor_water_level_cm"] * jitter, 1),
            "rain_3h_mm": round(f["rain_3h_mm"] * jitter, 1),
            "rain_24h_mm": round(f["rain_24h_mm"] * jitter, 1),
            "drain_blockage": round(f["drain_blockage"], 2),
        })  # fmt: skip
    return out


@metrics.log_metrics
@logger.inject_lambda_context
def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    scenario = str(event.get("scenario", "")).lower()
    if scenario not in physics.SCENARIOS:
        raise ValueError(f"scenario must be one of {sorted(physics.SCENARIOS)}")
    wards = static_doc(env("BUCKET"), "wards.json")["wards"]
    known = {w["ward_id"] for w in wards}
    targets = event.get("wards")
    if targets is not None:
        if not isinstance(targets, list) or not set(map(str, targets)) <= known:
            raise ValueError("wards must be a list of known ward ids")
        targets = tuple(str(t) for t in targets)

    batch = readings(wards, scenario, targets, event.get("seed"))
    pub = iot_data()  # boto3 clients are thread-safe
    published_at = datetime.now(UTC).isoformat(timespec="milliseconds")

    def send(r: dict[str, Any]) -> None:
        pub.publish(topic=TOPIC.format(ward=r["ward_id"]), qos=1, payload=json.dumps(r))

    with ThreadPoolExecutor(max_workers=PUBLISH_THREADS) as pool:
        list(pool.map(send, batch))  # list() re-raises the first publish error
    metrics.add_metric(name="SimulatedReadingsPublished", unit=MetricUnit.Count, value=len(batch))
    affected = sorted(r["ward_id"] for r in batch if r["scenario"] == scenario)
    logger.info("published scenario", extra={"scenario": scenario, "affected": affected})
    return {
        "scenario": scenario,
        "published": len(batch),
        "affected_wards": affected,
        "published_at": published_at,
    }
