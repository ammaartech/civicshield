"""IoT Rule -> Lambda: validate one sensor reading and store it in S3.

Invoked by the IoT rule `SELECT *, topic(3) AS topic_ward, timestamp() AS received_ms
FROM 'civicshield/sensors/+'`. Writes:
  raw/sensors/dt=<date>/<ward>/<ts>.json   archive (expires after 14 days)
  processed/sensors/latest/<ward>.json     overwritten; read by build_features

The server-side receive time (not the device clock) decides freshness.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.metrics import MetricUnit

from shared.aws import env, put_json, static_doc
from shared.constants import S3_RAW_SENSORS, S3_SENSOR_LATEST

logger = Logger()
metrics = Metrics()

RANGES = {
    "water_level_cm": (0.0, 500.0),
    "rain_3h_mm": (0.0, 500.0),
    "rain_24h_mm": (0.0, 1000.0),
    "drain_blockage": (0.0, 1.0),
}


class InvalidReading(ValueError):
    pass


def validate(event: dict[str, Any], known_wards: set[str]) -> dict[str, Any]:
    ward = str(event.get("ward_id") or event.get("topic_ward") or "").upper()
    if ward not in known_wards:
        raise InvalidReading(f"unknown ward {ward!r}")
    if event.get("topic_ward") and str(event["topic_ward"]).upper() != ward:
        raise InvalidReading("ward_id does not match topic")
    reading: dict[str, Any] = {"ward_id": ward}
    for field, (lo, hi) in RANGES.items():
        if field not in event:
            if field == "water_level_cm":
                raise InvalidReading("water_level_cm is required")
            continue
        try:
            value = float(event[field])
        except (TypeError, ValueError) as exc:
            raise InvalidReading(f"{field} is not a number") from exc
        if not lo <= value <= hi:
            raise InvalidReading(f"{field}={value} outside [{lo}, {hi}]")
        reading[field] = round(value, 3)
    received_ms = event.get("received_ms")
    received = (
        datetime.fromtimestamp(int(received_ms) / 1000, tz=UTC)
        if received_ms
        else datetime.now(UTC)
    )
    reading["ts"] = received.isoformat(timespec="seconds")
    reading["device_id"] = str(event.get("device_id", "unknown"))[:64]
    reading["scenario"] = str(event.get("scenario", ""))[:32] or None
    return reading


@metrics.log_metrics
@logger.inject_lambda_context
def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    bucket = env("BUCKET")
    wards = {w["ward_id"] for w in static_doc(bucket, "wards.json")["wards"]}
    try:
        reading = validate(event, wards)
    except InvalidReading as exc:
        logger.warning("rejected sensor reading", extra={"reason": str(exc), "event": event})
        metrics.add_metric(name="SensorReadingsRejected", unit=MetricUnit.Count, value=1)
        return {"stored": False, "reason": str(exc)}

    ts = reading["ts"]
    raw_key = f"{S3_RAW_SENSORS}dt={ts[:10]}/{reading['ward_id']}/{ts.replace(':', '')}.json"
    put_json(bucket, raw_key, reading)
    put_json(bucket, f"{S3_SENSOR_LATEST}{reading['ward_id']}.json", reading)
    metrics.add_metric(name="SensorReadingsStored", unit=MetricUnit.Count, value=1)
    return {"stored": True, "key": raw_key}
