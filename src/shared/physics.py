"""Synthetic, physics-inspired flood model used to (1) label training data and
(2) drive the sensor simulator, so both describe the same world.

THIS IS SYNTHETIC. The coefficients are hand-set to be plausible, not fitted to
real observations. docs/report_notes.md explains how real IMD rainfall, KSNDMC
telemetry and BBMP flood-incident records would replace it.

Flood label (ml/generate_dataset.py):
    z     = flood_logit(features)                      (see below)
    label = 1[z + N(0, NOISE_SD) > 0], then FLIP_RATE of labels flipped at random
so the true P(flood | features) = Phi(z / NOISE_SD), smoothed by the flips.
"""

from __future__ import annotations

import math

NOISE_SD = 1.3
FLIP_RATE = 0.02

# Coefficients of the flood logit. Grouped as: rainfall load, ground state,
# terrain/drainage vulnerability, live sensor evidence, history.
INTERCEPT = -8.5
W_RAIN_3H = 0.010  # per mm in the last 3 h (intensity drives urban flash floods)
W_RAIN_24H = 0.004  # per mm in the last 24 h
W_SOIL = 1.4  # saturated ground cannot absorb more
W_LOW_ELEV = 3.0  # x (1 - elevation_norm)
W_LAKE = 0.6  # lake-adjacent wards flood when tanks overflow
W_POOR_DRAIN = 1.8  # x (1 - drain_capacity)
W_BLOCKAGE = 1.6  # x drain_blockage
W_WATER = 0.03  # per cm of standing water measured by the ward sensor
W_HISTORY = 0.16  # per recorded past flood
W_RAIN_X_VULN = 0.045  # per mm of 3 h rain x vulnerability (low + poorly drained)


def vulnerability(elevation_norm: float, drain_capacity: float) -> float:
    """0 (high, well drained) .. 1 (low-lying, poorly drained)."""
    return 0.5 * (1.0 - elevation_norm) + 0.5 * (1.0 - drain_capacity)


def flood_logit(
    rain_3h_mm: float,
    rain_24h_mm: float,
    soil_saturation: float,
    elevation_norm: float,
    lake_adjacent: float,
    drain_capacity: float,
    drain_blockage: float,
    sensor_water_level_cm: float,
    historical_flood_count: float,
) -> float:
    vuln = vulnerability(elevation_norm, drain_capacity)
    return (
        INTERCEPT
        + W_RAIN_3H * rain_3h_mm
        + W_RAIN_24H * rain_24h_mm
        + W_SOIL * soil_saturation
        + W_LOW_ELEV * (1.0 - elevation_norm)
        + W_LAKE * lake_adjacent
        + W_POOR_DRAIN * (1.0 - drain_capacity)
        + W_BLOCKAGE * drain_blockage
        + W_WATER * sensor_water_level_cm
        + W_HISTORY * historical_flood_count
        + W_RAIN_X_VULN * rain_3h_mm * vuln
    )


def true_flood_prob(**features: float) -> float:
    """P(label = 1 | features) implied by the labelling rule (before flips)."""
    z = flood_logit(**features)
    phi = 0.5 * (1.0 + math.erf(z / (NOISE_SD * math.sqrt(2.0))))
    return FLIP_RATE + (1.0 - 2.0 * FLIP_RATE) * phi


def soil_from_rain(rain_24h_mm: float) -> float:
    """Expected soil saturation (0..1) after `rain_24h_mm` of rain."""
    return min(1.0, 0.2 + 0.7 * (1.0 - math.exp(-rain_24h_mm / 60.0)))


def water_level_cm(
    rain_3h_mm: float, elevation_norm: float, drain_capacity: float, drain_blockage: float
) -> float:
    """Expected standing water at a ward's sensor, before noise. Capped at 150 cm."""
    runoff = rain_3h_mm * (0.15 + 0.6 * vulnerability(elevation_norm, drain_capacity))
    return min(150.0, runoff * (0.6 + drain_blockage))


# Rain scenarios shared by the simulator and the scenario tests.
# rain_3h_mm is the ward rain-gauge's rolling 3-hour total.
SCENARIOS: dict[str, dict[str, float]] = {
    "clear": {"rain_3h_mm": 0.0, "rain_24h_mm": 0.0, "drain_blockage": 0.25},
    "moderate": {"rain_3h_mm": 25.0, "rain_24h_mm": 45.0, "drain_blockage": 0.3},
    "heavy": {"rain_3h_mm": 60.0, "rain_24h_mm": 110.0, "drain_blockage": 0.4},
    "cloudburst": {"rain_3h_mm": 120.0, "rain_24h_mm": 170.0, "drain_blockage": 0.55},
}

# A cloudburst is local by nature. Without --wards, the simulator drops it on this
# south-east cell (the Bellandur / Silk Board belt) and gives the rest of the city
# moderate rain, which is what makes the demo map show contrast and rerouting.
CLOUDBURST_CELL: tuple[str, ...] = (
    "BELLANDUR",
    "VARTHUR",
    "HSR_LAYOUT",
    "KORAMANGALA",
    "BTM_LAYOUT",
    "MARATHAHALLI",
    "SARJAPUR_ROAD",
    "MAHADEVAPURA",
)
CLOUDBURST_SURROUND = "moderate"


def scenario_for(ward_id: str, scenario: str, wards: tuple[str, ...] | None = None) -> str:
    """Scenario a ward actually gets. A cloudburst hits `wards` (default: the
    south-east cell) and the rest of the city gets moderate rain. Other
    scenarios apply to `wards`, or to every ward when `wards` is None, and the
    wards left out stay clear."""
    if scenario == "cloudburst":
        target = wards or CLOUDBURST_CELL
        return "cloudburst" if ward_id in target else CLOUDBURST_SURROUND
    if wards is None or ward_id in wards:
        return scenario
    return "clear"


def expected_features(ward: dict, scenario: str) -> dict[str, float]:
    """Noise-free feature row for one ward (static attributes + scenario)."""
    s = SCENARIOS[scenario]
    r3, r24, blockage = s["rain_3h_mm"], s["rain_24h_mm"], s["drain_blockage"]
    elev, drain = ward["elevation_norm"], ward["drain_capacity"]
    return {
        "rain_3h_mm": r3,
        "rain_24h_mm": r24,
        "soil_saturation": soil_from_rain(r24),
        "elevation_norm": elev,
        "lake_adjacent": float(ward["lake_adjacent"]),
        "drain_capacity": drain,
        "drain_blockage": blockage,
        "sensor_water_level_cm": water_level_cm(r3, elev, drain, blockage),
        "historical_flood_count": float(ward["historical_flood_count"]),
    }
