"""Tear down CivicShield (Phase 7). Irreversible: asks you to type "destroy".

Order:
  1. Disable the schedule (no cycle may start mid-teardown).
  2. Empty the S3 buckets (CDK does not auto-delete objects; see data_stack.py).
  3. `cdk destroy` every stack (newest first), including the opt-in CloudFront stack.
     CloudFormation removes the Lambdas, state machine, IoT thing/policy/rule/cert,
     SageMaker endpoint + config + model, tables, topic (and its subscriptions),
     log groups, alarms, dashboard and SSM parameters it created.
  4. Delete what lives outside CloudFormation: the demo-key SecureString.
  5. Optional --bootstrap: also delete the CDKToolkit stack + its asset bucket.
Then run scripts/teardown_check.py.

Usage: py tasks.py destroy [--yes] [--bootstrap]
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
REGION = "ap-south-1"
STACKS = ["CivicShield-Web", "CivicShield-Monitoring", "CivicShield-Api",
          "CivicShield-Pipeline", "CivicShield-ML", "CivicShield-Data"]  # fmt: skip


def empty_bucket(name: str) -> None:
    s3 = boto3.resource("s3", region_name=REGION).Bucket(name)
    try:
        s3.object_versions.delete()  # covers both versioned and unversioned buckets
        print(f"emptied s3://{name}")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "NoSuchBucket":
            raise
        print(f"s3://{name} already gone")


def main() -> int:
    args = set(sys.argv[1:])
    account = boto3.client("sts").get_caller_identity()["Account"]
    print(f"This DELETES every CivicShield resource in account {account} ({REGION}).")
    if "--yes" not in args and input('Type "destroy" to continue: ').strip() != "destroy":
        print("aborted")
        return 1

    sch = boto3.client("scheduler", region_name=REGION)
    try:
        cur = sch.get_schedule(Name="civicshield-predict-cycle")
        keep = ("ScheduleExpression", "FlexibleTimeWindow", "Target", "Description")
        sch.update_schedule(Name=cur["Name"], State="DISABLED",
                            **{k: cur[k] for k in keep if k in cur})  # fmt: skip
        print("schedule disabled")
    except sch.exceptions.ResourceNotFoundException:
        pass

    for bucket in (f"civicshield-data-{account}", f"civicshield-web-{account}"):
        empty_bucket(bucket)

    import tasks  # same tool resolver + pinned AWS environment as every other task

    cdk = tasks.tool("cdk")
    cmd = [cdk, "destroy", *STACKS, "--force", "-c", "hosting=cloudfront"]
    print("+", " ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True, env=tasks.ENV)

    ssm = boto3.client("ssm", region_name=REGION)
    try:
        ssm.delete_parameter(Name="/civicshield/api/demo-key")
        print("deleted SSM /civicshield/api/demo-key")
    except ssm.exceptions.ParameterNotFound:
        pass

    if "--bootstrap" in args:
        empty_bucket(f"cdk-hnb659fds-assets-{account}-{REGION}")
        cfn = boto3.client("cloudformation", region_name=REGION)
        cfn.delete_stack(StackName="CDKToolkit")
        cfn.get_waiter("stack_delete_complete").wait(StackName="CDKToolkit")
        print("deleted CDKToolkit (re-run `py tasks.py bootstrap` before any new deploy)")

    print("\nNow verify: py tasks.py teardown-check")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.exit(main())
