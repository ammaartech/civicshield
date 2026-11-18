"""List anything CivicShield left behind (read-only). Exit code 1 if anything is found.

Checks the tag project=civicshield through the Resource Groups Tagging API (in
ap-south-1 and us-east-1), plus untaggable or easily-missed resources by name:
S3 buckets, SSM parameters, IoT things/certificates/policies/rules, log groups,
SageMaker endpoints/configs/models, EventBridge schedules and the CDKToolkit stack.

Usage: py tasks.py teardown-check
"""

from __future__ import annotations

import sys

import boto3

REGION = "ap-south-1"


def tagged(region: str) -> list[str]:
    api = boto3.client("resourcegroupstaggingapi", region_name=region)
    arns: list[str] = []
    for page in api.get_paginator("get_resources").paginate(
        TagFilters=[{"Key": "project", "Values": ["civicshield"]}]
    ):
        arns += [r["ResourceARN"] for r in page["ResourceTagMappingList"]]
    return arns


def by_name() -> list[str]:
    left: list[str] = []
    s3 = boto3.client("s3", region_name=REGION)
    left += [
        f"s3://{b['Name']}"
        for b in s3.list_buckets()["Buckets"]
        if b["Name"].startswith("civicshield-")
    ]
    ssm = boto3.client("ssm", region_name=REGION)
    for page in ssm.get_paginator("get_parameters_by_path").paginate(
        Path="/civicshield", Recursive=True
    ):
        left += [f"ssm:{p['Name']}" for p in page["Parameters"]]
    iot = boto3.client("iot", region_name=REGION)
    left += [
        f"iot thing {t['thingName']}"
        for t in iot.list_things()["things"]
        if t["thingName"].startswith("civicshield")
    ]
    left += [
        f"iot policy {p['policyName']}"
        for p in iot.list_policies()["policies"]
        if p["policyName"].startswith("civicshield")
    ]
    left += [
        f"iot rule {r['ruleName']}"
        for r in iot.list_topic_rules()["rules"]
        if r["ruleName"].startswith("civicshield")
    ]
    for cert in iot.list_certificates()["certificates"]:
        policies = iot.list_attached_policies(target=cert["certificateArn"])["policies"]
        if any(p["policyName"].startswith("civicshield") for p in policies) or not policies:
            left.append(f"iot certificate {cert['certificateId'][:12]}... ({cert['status']})")
    logs = boto3.client("logs", region_name=REGION)
    for page in logs.get_paginator("describe_log_groups").paginate():
        left += [
            f"log group {g['logGroupName']}"
            for g in page["logGroups"]
            if "civicshield" in g["logGroupName"]
        ]
    sm = boto3.client("sagemaker", region_name=REGION)
    left += [
        f"sagemaker endpoint {e['EndpointName']}"
        for e in sm.list_endpoints(NameContains="civicshield")["Endpoints"]
    ]
    left += [
        f"sagemaker endpoint-config {c['EndpointConfigName']}"
        for c in sm.list_endpoint_configs(NameContains="ServerlessConfig")["EndpointConfigs"]
    ]
    left += [
        f"sagemaker model {m['ModelName']}"
        for m in sm.list_models(NameContains="FloodModel")["Models"]
    ]
    sch = boto3.client("scheduler", region_name=REGION)
    schedules = sch.list_schedules(NamePrefix="civicshield")["Schedules"]
    left += [f"schedule {s['Name']}" for s in schedules]
    cfn = boto3.client("cloudformation", region_name=REGION)
    live = ["CREATE_COMPLETE", "UPDATE_COMPLETE", "ROLLBACK_COMPLETE", "DELETE_FAILED"]
    for s in cfn.list_stacks(StackStatusFilter=live)["StackSummaries"]:
        if s["StackName"].startswith("CivicShield") or s["StackName"] == "CDKToolkit":
            left.append(f"stack {s['StackName']} ({s['StackStatus']})")
    return left


def main() -> int:
    left = [f"tagged {a}" for r in (REGION, "us-east-1") for a in tagged(r)] + by_name()
    if not left:
        print("Clean: no CivicShield resources left.")
        return 0
    print(f"{len(left)} CivicShield resource(s) still exist:")
    for item in sorted(set(left)):
        print("  -", item)
    return 1


if __name__ == "__main__":
    sys.exit(main())
