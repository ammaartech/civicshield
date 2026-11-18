"""Generate the synthetic training set: 30 wards x N historical storm scenarios.

Each scenario is one storm (or dry spell) over Bengaluru. Rain varies by ward,
the sensors respond via ml/physics.py, and the label comes from the noisy
logistic rule documented there. Deterministic for a given --seed.

Usage: python ml/generate_dataset.py [--scenarios 1700] [--seed 42] [--out ml/output/dataset.csv]
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ml"), str(ROOT / "src")]

from shared import physics  # noqa: E402
from shared.constants import FEATURES  # noqa: E402

WARDS = ROOT / "data" / "static" / "wards.json"
DEFAULT_OUT = ROOT / "ml" / "output" / "dataset.csv"

# Storm regimes: (name, probability, 3-hour rain range in mm). Bengaluru gets
# many dry or light days and a heavy tail of cloudbursts; oversampling the tail
# a little gives the model enough positive examples.
REGIMES = (
    ("dry", 0.35, (0.0, 2.0)),
    ("light", 0.25, (2.0, 15.0)),
    ("moderate", 0.18, (15.0, 45.0)),
    ("heavy", 0.14, (45.0, 90.0)),
    ("extreme", 0.08, (90.0, 180.0)),
)


def generate(wards: list[dict], n_scenarios: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    names = [r[0] for r in REGIMES]
    probs = [r[1] for r in REGIMES]
    rows: list[list[float]] = []
    labels: list[int] = []
    n_w = len(wards)
    elev = np.array([w["elevation_norm"] for w in wards])
    drain = np.array([w["drain_capacity"] for w in wards])
    lake = np.array([float(w["lake_adjacent"]) for w in wards])
    hist = np.array([float(w["historical_flood_count"]) for w in wards])

    for _ in range(n_scenarios):
        regime = rng.choice(len(names), p=probs)
        lo, hi = REGIMES[regime][2]
        storm_r3 = rng.uniform(lo, hi)
        # Spatial variation: each ward gets the storm scaled by a lognormal factor.
        r3 = np.clip(storm_r3 * rng.lognormal(0.0, 0.35, n_w), 0.0, 250.0)
        r24 = r3 * rng.uniform(1.0, 2.5, n_w) + rng.gamma(1.0, 4.0, n_w)
        soil = np.clip(
            np.array([physics.soil_from_rain(v) for v in r24]) + rng.normal(0, 0.08, n_w), 0, 1
        )
        debris = 0.15 if names[regime] == "extreme" else 0.0  # storms wash debris into drains
        blockage = np.clip(rng.beta(2.0, 5.0, n_w) + debris, 0, 1)
        water = np.array(
            [physics.water_level_cm(r3[i], elev[i], drain[i], blockage[i]) for i in range(n_w)]
        )
        water = np.clip(water * rng.lognormal(0.0, 0.25, n_w) + rng.normal(0, 2.0, n_w), 0, 150)

        for i in range(n_w):
            f = {
                "rain_3h_mm": r3[i],
                "rain_24h_mm": r24[i],
                "soil_saturation": soil[i],
                "elevation_norm": elev[i],
                "lake_adjacent": lake[i],
                "drain_capacity": drain[i],
                "drain_blockage": blockage[i],
                "sensor_water_level_cm": water[i],
                "historical_flood_count": hist[i],
            }
            z = physics.flood_logit(**f) + rng.normal(0.0, physics.NOISE_SD)
            label = int(z > 0)
            if rng.random() < physics.FLIP_RATE:
                label = 1 - label
            rows.append([round(float(f[k]), 4) for k in FEATURES])
            labels.append(label)

    return np.column_stack([np.array(labels, dtype=float), np.array(rows)])


def write_csv(data: np.ndarray, out: Path) -> None:
    """SageMaker XGBoost layout: label in the first column. A header is written
    for humans; train.py skips it."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["flood", *FEATURES])
        for row in data:
            writer.writerow([int(row[0]), *(f"{v:g}" for v in row[1:])])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scenarios", type=int, default=1700)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    wards = json.loads(WARDS.read_text(encoding="utf-8"))["wards"]
    data = generate(wards, args.scenarios, args.seed)
    write_csv(data, args.out)
    pos = data[:, 0].mean()
    print(f"wrote {len(data)} rows ({len(wards)} wards x {args.scenarios} scenarios) "
          f"to {args.out}; flood rate {pos:.1%}")  # fmt: skip


if __name__ == "__main__":
    main()
