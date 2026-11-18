"""Run one PredictCycle now and print its summary (for the live demo).

Uses StartSyncExecution (Express workflows can run synchronously), so the result
is printed as soon as the cycle finishes, usually in a few seconds.

Usage: py tasks.py cycle
"""

from __future__ import annotations

import json
import sys

import boto3

SSM_STATE_MACHINE = "/civicshield/pipeline/state-machine-arn"


def main() -> int:
    arn = boto3.client("ssm").get_parameter(Name=SSM_STATE_MACHINE)["Parameter"]["Value"]
    out = boto3.client("stepfunctions").start_sync_execution(
        stateMachineArn=arn, input=json.dumps({"trigger": "manual"})
    )
    seconds = (out["stopDate"] - out["startDate"]).total_seconds()
    print(f"status {out['status']} in {seconds:.1f} s")
    if out["status"] != "SUCCEEDED":
        print(out.get("error"), out.get("cause"), sep="\n")
        return 1
    print(json.dumps(json.loads(out["output"]), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
