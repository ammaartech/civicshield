"""Step 2 of PredictCycle: weather + latest sensor readings + static ward data
-> one feature row per ward (and the CSV body for the model).

Sensor readings are read from processed/sensors/latest/<WARD>.json (one small
object per ward, overwritten by ingest_sensor), fetched in parallel.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.metrics import MetricUnit

from shared.aws import client, env, get_json, static_doc
from shared.constants import S3_SENSOR_LATEST
from shared.features import fresh, to_csv, to_row, ward_features

logger = Logger()
metrics = Metrics()


def latest_sensors(bucket: str) -> dict[str, dict[str, Any]]:
    listed = client("s3").list_objects_v2(Bucket=bucket, Prefix=S3_SENSOR_LATEST)
    keys = [o["Key"] for o in listed.get("Contents", []) if o["Key"].endswith(".json")]

    def load(key: str) -> dict[str, Any] | None:
        try:
            return get_json(bucket, key)
        except Exception:
            logger.exception("could not read sensor file", extra={"key": key})
            return None

    with ThreadPoolExecutor(max_workers=30) as pool:  # one round trip for 30 wards
        docs = list(pool.map(load, keys))
    return {d["ward_id"]: d for d in docs if d and "ward_id" in d}


@metrics.log_metrics
@logger.inject_lambda_context
def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    bucket = env("BUCKET")
    now = datetime.now(UTC)
    wards = static_doc(bucket, "wards.json")["wards"]
    weather = event.get("weather", {}).get("wards", {})
    sensors = latest_sensors(bucket)

    ward_ids, rows, inputs = [], [], {}
    for w in wards:
        feats, source = ward_features(w, weather.get(w["ward_id"]), sensors.get(w["ward_id"]), now)
        ward_ids.append(w["ward_id"])
        rows.append(to_row(feats))
        inputs[w["ward_id"]] = {
            "rain_3h_mm": feats["rain_3h_mm"],
            "water_level_cm": feats["sensor_water_level_cm"],
            "water_source": source,
        }

    live = sum(fresh(sensors.get(w), now) for w in ward_ids)
    metrics.add_metric(name="FreshSensorWards", unit=MetricUnit.Count, value=live)
    logger.info("features built", extra={"wards": len(rows), "fresh_sensor_wards": live})
    return {"ward_ids": ward_ids, "rows": rows, "csv": to_csv(rows), "inputs": inputs}
