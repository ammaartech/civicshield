"""Day-to-day operations on the deployed pipeline (no infrastructure changes).

  demo on|off            enable/disable the 15-minute schedule
  simulate SCENARIO [WARD ...]
                         publish simulated sensor readings via IoT Core
                         (clear | moderate | heavy | cloudburst)
  subscribe EMAIL        subscribe an email to alerts (AWS sends a confirm link)

Run through tasks.py: py tasks.py demo-on | demo-off | simulate cloudburst | subscribe a@b.c
Note: the schedule's DISABLED default is restored by the next `cdk deploy` of the
pipeline stack, which is the safe direction.
"""

from __future__ import annotations

import json
import re
import sys

import boto3

PREFIX = "/civicshield/pipeline/"
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def param(name: str) -> str:
    return boto3.client("ssm").get_parameter(Name=PREFIX + name)["Parameter"]["Value"]


def demo(state: str) -> None:
    sch = boto3.client("scheduler")
    name = param("schedule-name")
    current = sch.get_schedule(Name=name)
    keep = (
        "ScheduleExpression",
        "FlexibleTimeWindow",
        "Target",
        "Description",
        "ScheduleExpressionTimezone",
        "StartDate",
        "EndDate",
        "KmsKeyArn",
        "ActionAfterCompletion",
    )
    sch.update_schedule(
        Name=name,
        GroupName=current["GroupName"],
        State="ENABLED" if state == "on" else "DISABLED",
        **{k: current[k] for k in keep if k in current},
    )
    print(f"schedule {name}: {sch.get_schedule(Name=name)['State']}")


def simulate(scenario: str, wards: list[str]) -> None:
    payload: dict = {"scenario": scenario}
    if wards:
        payload["wards"] = [w.upper() for w in wards]
    out = boto3.client("lambda").invoke(
        FunctionName=param("simulate-function"), Payload=json.dumps(payload).encode()
    )
    body = json.loads(out["Payload"].read())
    if out.get("FunctionError"):
        sys.exit(f"simulate failed: {body}")
    print(json.dumps(body, indent=2))
    print("Readings arrive in S3 within a second or two; then run: py tasks.py cycle")


def subscribe(email: str) -> None:
    if not EMAIL.match(email):
        sys.exit(f"not an email address: {email!r}")
    sns = boto3.client("sns")
    out = sns.subscribe(TopicArn=param("topic-arn"), Protocol="email", Endpoint=email)
    print(f"subscription {out['SubscriptionArn']}")
    print("AWS has emailed a confirmation link; alerts start after it is clicked.")


def main(argv: list[str]) -> None:
    if len(argv) >= 2 and argv[0] == "demo" and argv[1] in ("on", "off"):
        demo(argv[1])
    elif len(argv) >= 2 and argv[0] == "simulate":
        simulate(argv[1], argv[2:])
    elif len(argv) == 2 and argv[0] == "subscribe":
        subscribe(argv[1])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
