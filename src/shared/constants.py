"""Single source of truth for thresholds, feature order and names (CLAUDE.md Section 5.3).

Imported by every Lambda (via the shared layer), the ML scripts, the simulator and
the tests, so a threshold changes in exactly one place.
"""

from __future__ import annotations

# ---------------------------------------------------------------- model contract
# Column order of every feature row sent to the model (CSV, no header).
# Changing this order requires retraining (ml/train.py).
FEATURES: tuple[str, ...] = (
    "rain_3h_mm",
    "rain_24h_mm",
    "soil_saturation",
    "elevation_norm",
    "lake_adjacent",
    "drain_capacity",
    "drain_blockage",
    "sensor_water_level_cm",
    "historical_flood_count",
)
ENDPOINT_NAME = "civicshield-flood-xgb"
MODEL_FILE = "flood_xgb.json"  # in src/shared/model/, also packed into model.tar.gz

# ---------------------------------------------------------------- risk levels
LEVEL_SEVERE = 0.80
LEVEL_HIGH = 0.60
LEVEL_MEDIUM = 0.35
LEVELS: tuple[str, ...] = ("LOW", "MEDIUM", "HIGH", "SEVERE")  # ordered by severity

# ---------------------------------------------------------------- accessibility
WARD_IMPASSABLE_PROB = 0.80  # ward cannot be entered if flood_prob > this
HOSPITAL_OFFLINE_PROB = 0.75  # hospital unusable if its ward's flood_prob > this
EDGE_FLOOD_FACTOR = 4.0  # edge cost = base_minutes * (1 + 4 * flood_prob_of_destination)
ACCESS_GOOD_MAX_MIN = 15.0
ACCESS_STRAINED_MAX_MIN = 30.0
ACCESS: tuple[str, ...] = ("GOOD", "STRAINED", "CRITICAL", "CUT_OFF")  # ordered by severity
CITY_SPEED_KMH = 20.0  # assumed city driving speed (graph.json uses the same)

# ---------------------------------------------------------------- plain wording
# Stored codes stay LOW/MEDIUM/...; people read these (email, dashboard).
LEVEL_LABELS = {"LOW": "Low", "MEDIUM": "Watch", "HIGH": "Warning", "SEVERE": "Danger"}
LEVEL_MEANING = {
    "LOW": "flooding unlikely",
    "MEDIUM": "flooding possible",
    "HIGH": "flooding likely",
    "SEVERE": "flooding very likely, roads impassable",
}
ACCESS_LABELS = {
    "GOOD": "Good access",
    "STRAINED": "Slower access",
    "CRITICAL": "Hard to reach",
    "CUT_OFF": "No safe route",
}
ACCESS_MEANING = {
    "GOOD": "a hospital within 15 minutes",
    "STRAINED": "nearest open hospital 15 to 30 minutes away",
    "CRITICAL": "nearest open hospital over 30 minutes away",
    "CUT_OFF": "ambulances cannot get through",
}

# ---------------------------------------------------------------- inputs
SENSOR_MAX_AGE_MIN = 30  # older sensor readings are ignored by build_features
DEFAULT_DRAIN_BLOCKAGE = 0.3  # used when no drain sensor has reported

# ---------------------------------------------------------------- storage
TTL_DAYS = 7
LATEST_PREFIX = "LATEST#"  # WardRisk item ward_id="LATEST#<WARD>", ts="LATEST"
LATEST_SK = "LATEST"
CYCLE_PK = "CYCLE"  # CycleRuns partition key
SSM_PREFIX = "/civicshield"
TAGS = {"project": "civicshield", "env": "demo", "owner": "faisal"}  # on every resource

# S3 key layout inside the data bucket
S3_STATIC = "static/"
S3_RAW_SENSORS = "raw/sensors/"
S3_RAW_WEATHER = "raw/weather/"
S3_SENSOR_LATEST = "processed/sensors/latest/"
S3_WEATHER_LAST_GOOD = "processed/weather/last_good.json"
S3_MODELS = "models/"


def level_for(prob: float) -> str:
    """LOW / MEDIUM / HIGH / SEVERE for a flood probability."""
    if prob >= LEVEL_SEVERE:
        return "SEVERE"
    if prob >= LEVEL_HIGH:
        return "HIGH"
    if prob >= LEVEL_MEDIUM:
        return "MEDIUM"
    return "LOW"


def access_for(eta_min: float | None) -> str:
    """GOOD / STRAINED / CRITICAL by travel time; CUT_OFF when unreachable (None)."""
    if eta_min is None:
        return "CUT_OFF"
    if eta_min <= ACCESS_GOOD_MAX_MIN:
        return "GOOD"
    if eta_min <= ACCESS_STRAINED_MAX_MIN:
        return "STRAINED"
    return "CRITICAL"
