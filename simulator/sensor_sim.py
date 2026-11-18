"""OPTIONAL laptop sensor simulator: behaves like 30 field devices publishing
water-level / rain-gauge / drain readings to AWS IoT Core over MQTT + TLS 1.2,
authenticated with the thing's X.509 certificate (port 8883).

The dashboard's "Simulate scenario" button does the same thing from the cloud
without a certificate; this script exists to show a real device connection.

Setup once:  py tasks.py sim-setup
Run:         py tasks.py sim --scenario cloudburst [--wards BELLANDUR HSR_LAYOUT]
                             [--interval 5] [--rounds 3]
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import boto3
import paho.mqtt.client as mqtt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from shared import physics  # noqa: E402

CERTS = ROOT / "simulator" / "certs"
THING = "civicshield-sensor-sim"  # MQTT client id must match the IoT policy


def main() -> None:
    ap = argparse.ArgumentParser(description="CivicShield MQTT sensor simulator")
    ap.add_argument("--scenario", choices=list(physics.SCENARIOS), default="cloudburst")
    ap.add_argument("--wards", nargs="*", help="target wards (default: whole city / SE cell)")
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between rounds")
    ap.add_argument("--rounds", type=int, default=1, help="how many rounds of readings")
    args = ap.parse_args()

    for f in ("device.key", "device.crt", "AmazonRootCA1.pem"):
        if not (CERTS / f).exists():
            sys.exit(f"missing simulator/certs/{f}: run `py tasks.py sim-setup` first")

    wards = json.loads((ROOT / "data" / "static" / "wards.json").read_text())["wards"]
    targets = tuple(w.upper() for w in args.wards) if args.wards else None
    endpoint = boto3.client("iot").describe_endpoint(endpointType="iot:Data-ATS")["endpointAddress"]

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=THING)
    client.tls_set(
        ca_certs=str(CERTS / "AmazonRootCA1.pem"),
        certfile=str(CERTS / "device.crt"),
        keyfile=str(CERTS / "device.key"),
    )
    client.connect(endpoint, 8883, keepalive=30)
    client.loop_start()
    print(f"connected to {endpoint}:8883 as {THING} (mutual TLS)")

    rng = random.Random()
    try:
        for n in range(args.rounds):
            for w in wards:
                actual = physics.scenario_for(w["ward_id"], args.scenario, targets)
                f = physics.expected_features(w, actual)
                jitter = rng.uniform(0.92, 1.08)
                reading = {
                    "ward_id": w["ward_id"],
                    "device_id": f"laptop-{w['ward_id'].lower()}",
                    "scenario": actual,
                    "water_level_cm": round(f["sensor_water_level_cm"] * jitter, 1),
                    "rain_3h_mm": round(f["rain_3h_mm"] * jitter, 1),
                    "rain_24h_mm": round(f["rain_24h_mm"] * jitter, 1),
                    "drain_blockage": round(f["drain_blockage"], 2),
                }
                info = client.publish(f"civicshield/sensors/{w['ward_id']}", json.dumps(reading),
                                      qos=1)  # fmt: skip
                info.wait_for_publish(timeout=10)
            print(f"round {n + 1}/{args.rounds}: published {len(wards)} readings ({args.scenario})")
            if n + 1 < args.rounds:
                time.sleep(args.interval)
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
