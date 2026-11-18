"""Step 1 of PredictCycle: rainfall + soil moisture for all 30 ward centroids.

One batched Open-Meteo request (free, no API key) with every centroid as a
comma-separated list. Timeout + retry. If Open-Meteo fails, the last known
good result in S3 is reused, so a weather outage never stops the cycle.

Per ward:
  rain_3h_mm    precipitation summed over the current hour and the 2 before it
  rain_24h_mm   precipitation summed over the last 24 hours
  soil_moisture soil_moisture_0_to_1cm (m3/m3) for the current hour
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from typing import Any

from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.metrics import MetricUnit

from shared.aws import env, get_json, put_json, static_doc
from shared.constants import S3_RAW_WEATHER, S3_WEATHER_LAST_GOOD

logger = Logger()
metrics = Metrics()

API = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_S = 6
ATTEMPTS = 2


def build_url(wards: list[dict[str, Any]]) -> str:
    query = {
        "latitude": ",".join(f"{w['lat']:.4f}" for w in wards),
        "longitude": ",".join(f"{w['lon']:.4f}" for w in wards),
        "hourly": "precipitation,soil_moisture_0_to_1cm",
        "past_days": 1,
        "forecast_days": 1,
        "timezone": "UTC",
    }
    return f"{API}?{urllib.parse.urlencode(query, safe=',')}"


def fetch(url: str) -> Any:
    last: Exception | None = None
    for attempt in range(ATTEMPTS):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "civicshield-demo/1.0"})
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # noqa: S310
                return json.loads(resp.read())
        except Exception as exc:  # network, HTTP or JSON error: retry once, then give up
            last = exc
            time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(f"Open-Meteo failed after {ATTEMPTS} attempts: {last}")


def summarise(location: dict[str, Any], now: datetime) -> dict[str, float | None]:
    hourly = location["hourly"]
    hour = now.strftime("%Y-%m-%dT%H:00")
    times = hourly["time"]
    idx = times.index(hour) if hour in times else len(times) - 1
    precip = [p or 0.0 for p in hourly["precipitation"]]
    soil = hourly.get("soil_moisture_0_to_1cm") or []
    return {
        "rain_3h_mm": round(sum(precip[max(0, idx - 2) : idx + 1]), 2),
        "rain_24h_mm": round(sum(precip[max(0, idx - 23) : idx + 1]), 2),
        "soil_moisture": soil[idx] if idx < len(soil) else None,
    }


def parse(doc: Any, wards: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    locations = doc if isinstance(doc, list) else [doc]
    if len(locations) != len(wards):
        raise RuntimeError(f"expected {len(wards)} locations, got {len(locations)}")
    return {w["ward_id"]: summarise(loc, now) for w, loc in zip(wards, locations, strict=True)}


@metrics.log_metrics
@logger.inject_lambda_context
def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    bucket = env("BUCKET")
    cycle_id = event["cycle_id"]
    now = datetime.now(UTC)
    wards = static_doc(bucket, "wards.json")["wards"]
    try:
        per_ward = parse(fetch(build_url(wards)), wards, now)
        doc = {"fetched_at": now.isoformat(timespec="seconds"), "wards": per_ward}
        put_json(bucket, f"{S3_RAW_WEATHER}{cycle_id.replace(':', '')}.json", doc)
        put_json(bucket, S3_WEATHER_LAST_GOOD, doc)
        source = "open-meteo"
    except Exception:
        logger.exception("weather fetch failed; using last known good file")
        metrics.add_metric(name="WeatherFallbackUsed", unit=MetricUnit.Count, value=1)
        try:
            doc = get_json(bucket, S3_WEATHER_LAST_GOOD)
            source = "last-good"
        except Exception:
            logger.exception("no last-good weather either; assuming no rain")
            doc = {"fetched_at": None, "wards": {}}
            source = "none"

    max_r3 = max((w.get("rain_3h_mm") or 0.0 for w in doc["wards"].values()), default=0.0)
    logger.info("weather ready", extra={"source": source, "max_rain_3h_mm": max_r3})
    return {"source": source, "fetched_at": doc["fetched_at"], "wards": doc["wards"]}
