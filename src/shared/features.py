"""Turn weather + sensor readings + static ward data into model feature rows.

Merge rules (documented in docs/report_notes.md):
- Rain: the larger of the Open-Meteo value and the ward rain gauge, because a
  gauge sees local cloudbursts that a 10 km weather grid smooths away.
- Soil saturation: average of the rain-based estimate (what the model was trained
  on) and Open-Meteo's 0-1 cm soil moisture, normalised to 0..1.
- Water level / drain blockage: from a sensor reading if one arrived in the last
  SENSOR_MAX_AGE_MIN minutes. Otherwise a "virtual sensor" estimate from the same
  physics as training, so the model never sees a missing value it wasn't trained on.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from . import physics
from .constants import DEFAULT_DRAIN_BLOCKAGE, FEATURES, SENSOR_MAX_AGE_MIN

# Open-Meteo soil_moisture_0_to_1cm is m3/m3: ~0.10 is bone dry, ~0.45 saturated.
SOIL_DRY, SOIL_WET = 0.10, 0.45


def soil_from_moisture(m3m3: float | None) -> float | None:
    if m3m3 is None:
        return None
    return min(1.0, max(0.0, (m3m3 - SOIL_DRY) / (SOIL_WET - SOIL_DRY)))


def fresh(reading: dict[str, Any] | None, now: datetime) -> bool:
    if not reading or "ts" not in reading:
        return False
    try:
        ts = datetime.fromisoformat(str(reading["ts"]).replace("Z", "+00:00"))
    except ValueError:
        return False
    return now - ts <= timedelta(minutes=SENSOR_MAX_AGE_MIN)


def ward_features(
    ward: dict[str, Any],
    weather: dict[str, Any] | None,
    sensor: dict[str, Any] | None,
    now: datetime,
) -> tuple[dict[str, float], str]:
    """Feature dict for one ward, and where the water level came from
    ("sensor" or "estimated")."""
    weather = weather or {}
    sensor = sensor if fresh(sensor, now) else None
    r3 = float(weather.get("rain_3h_mm") or 0.0)
    r24 = float(weather.get("rain_24h_mm") or 0.0)
    if sensor:
        r3 = max(r3, float(sensor.get("rain_3h_mm") or 0.0))
        r24 = max(r24, float(sensor.get("rain_24h_mm") or sensor.get("rain_3h_mm") or 0.0))
    r24 = max(r24, r3)

    soil = physics.soil_from_rain(r24)
    measured = soil_from_moisture(weather.get("soil_moisture"))
    if measured is not None:
        soil = 0.5 * soil + 0.5 * measured

    elev, drain = float(ward["elevation_norm"]), float(ward["drain_capacity"])
    if sensor:
        blockage = float(sensor.get("drain_blockage", DEFAULT_DRAIN_BLOCKAGE))
        water = float(sensor.get("water_level_cm") or 0.0)
        source = "sensor"
    else:
        blockage = DEFAULT_DRAIN_BLOCKAGE
        water = physics.water_level_cm(r3, elev, drain, blockage)
        source = "estimated"

    feats = {
        "rain_3h_mm": round(r3, 2),
        "rain_24h_mm": round(r24, 2),
        "soil_saturation": round(soil, 4),
        "elevation_norm": elev,
        "lake_adjacent": 1.0 if ward["lake_adjacent"] else 0.0,
        "drain_capacity": drain,
        "drain_blockage": round(min(1.0, max(0.0, blockage)), 4),
        "sensor_water_level_cm": round(min(150.0, max(0.0, water)), 2),
        "historical_flood_count": float(ward["historical_flood_count"]),
    }
    return feats, source


def to_row(feats: dict[str, float]) -> list[float]:
    return [feats[f] for f in FEATURES]


def to_csv(rows: list[list[float]]) -> str:
    """CSV body for the SageMaker XGBoost container: no header, one row per ward."""
    return "\n".join(",".join(f"{v:g}" for v in row) for row in rows)
