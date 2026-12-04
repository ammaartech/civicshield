"""Day-to-day operations on the deployed pipeline (no infrastructure changes).

  demo on|off            enable/disable the 15-minute cycle AND the 5-minute
                         model keep-warm ping (no cold starts during a demo)
  simulate SCENARIO [WARD ...]
                         publish simulated sensor readings via IoT Core
                         (clear | moderate | heavy | cloudburst)
  subscribe EMAIL        subscribe an email to alerts (SES sends a verify link)
  alerts SENDER [URL]    send HTML alerts from SENDER via SES (SES verifies it);
                         URL = dashboard link shown in the email

Run through tasks.py: py tasks.py demo-on | demo-off | simulate cloudburst | subscribe a@b.c
Note: the schedule's DISABLED default is restored by the next `cdk deploy` of the
pipeline stack, which is the safe direction.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from shared.constants import SSM_PREFIX, TAGS  # noqa: E402

PREFIX = f"{SSM_PREFIX}/pipeline/"
ALERTS_PREFIX = f"{SSM_PREFIX}/alerts/"
TAG_LIST = [{"Key": k, "Value": v} for k, v in TAGS.items()]
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def param(name: str) -> str:
    return boto3.client("ssm").get_parameter(Name=PREFIX + name)["Parameter"]["Value"]


def demo(state: str) -> None:
    for which in ("schedule-name", "warm-schedule-name"):
        _toggle(param(which), state)
    if state == "on":  # wake the model now rather than at the first 5-minute tick
        boto3.client("lambda").invoke(
            FunctionName="civicshield-invoke-model", InvocationType="Event", Payload=b'{"warm": 1}'
        )
        print("model warm-up started")


def _toggle(name: str, state: str) -> None:
    sch = boto3.client("scheduler")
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


def _verify(email: str) -> None:
    if not EMAIL.match(email):
        sys.exit(f"not an email address: {email!r}")
    ses = boto3.client("sesv2")
    try:
        ses.create_email_identity(EmailIdentity=email, Tags=TAG_LIST)
        print(f"SES is emailing {email} a verification link (from Amazon Web Services).")
    except ses.exceptions.AlreadyExistsException:
        status = ses.get_email_identity(EmailIdentity=email)["VerificationStatus"]
        print(f"{email} is already registered with SES (verification: {status}).")


def subscribe(email: str) -> None:
    _verify(email)
    print("Alerts start once the link is clicked.")


def alerts(sender: str, url: str | None) -> None:
    """Configure HTML alert emails: the From address (an SES identity) and the
    dashboard link. Until the sender is verified, alerts go out by SNS."""
    _verify(sender)
    ssm = boto3.client("ssm")
    for name, value in (("sender", sender), ("dashboard-url", url)):
        if value:
            ssm.put_parameter(Name=ALERTS_PREFIX + name, Value=value, Type="String",
                              Overwrite=True)  # fmt: skip
            print(f"SSM {ALERTS_PREFIX}{name} = {value}")
    print("Click the verification link; the next alert is sent as HTML via SES.")


def main(argv: list[str]) -> None:
    if len(argv) >= 2 and argv[0] == "demo" and argv[1] in ("on", "off"):
        demo(argv[1])
    elif len(argv) >= 2 and argv[0] == "simulate":
        simulate(argv[1], argv[2:])
    elif len(argv) == 2 and argv[0] == "subscribe":
        subscribe(argv[1])
    elif len(argv) in (2, 3) and argv[0] == "alerts":
        alerts(argv[1], argv[2] if len(argv) == 3 else None)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
