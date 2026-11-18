"""Synthesize the data stack and check its security and cost settings (no AWS calls)."""

from __future__ import annotations

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Match, Template

from stacks import apply_tags
from stacks.data_stack import DataStack

ACCOUNT = "123456789012"


@pytest.fixture(scope="module")
def template() -> Template:
    app = cdk.App()
    stack = DataStack(app, "TestData", env=cdk.Environment(account=ACCOUNT, region="ap-south-1"))
    apply_tags(app)
    return Template.from_stack(stack)


def test_bucket_is_private_encrypted_and_expires_raw(template: Template) -> None:
    template.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "BucketName": f"civicshield-data-{ACCOUNT}",
            "PublicAccessBlockConfiguration": {
                "BlockPublicAcls": True,
                "BlockPublicPolicy": True,
                "IgnorePublicAcls": True,
                "RestrictPublicBuckets": True,
            },
            "BucketEncryption": {
                "ServerSideEncryptionConfiguration": [
                    {"ServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}
                ]
            },
            "LifecycleConfiguration": {
                "Rules": Match.array_with(
                    [Match.object_like({"Prefix": "raw/", "ExpirationInDays": 14})]
                )
            },
            "Tags": Match.array_with([{"Key": "project", "Value": "civicshield"}]),
        },
    )


def test_bucket_policy_denies_plain_http(template: Template) -> None:
    template.has_resource_properties(
        "AWS::S3::BucketPolicy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Effect": "Deny",
                                "Condition": {"Bool": {"aws:SecureTransport": "false"}},
                            }
                        )
                    ]
                )
            }
        },
    )


@pytest.mark.parametrize(
    "name, pk, sk",
    [("WardRisk", "ward_id", "ts"), ("CycleRuns", "pk", "cycle_id")],
)
def test_tables_on_demand_with_ttl(template: Template, name: str, pk: str, sk: str) -> None:
    template.has_resource_properties(
        "AWS::DynamoDB::Table",
        {
            "TableName": name,
            "BillingMode": "PAY_PER_REQUEST",
            "KeySchema": [
                {"AttributeName": pk, "KeyType": "HASH"},
                {"AttributeName": sk, "KeyType": "RANGE"},
            ],
            "TimeToLiveSpecification": {"AttributeName": "ttl", "Enabled": True},
            "Tags": Match.array_with([{"Key": "project", "Value": "civicshield"}]),
        },
    )


def test_ssm_parameters(template: Template) -> None:
    for name in ("bucket-name", "ward-risk-table", "cycle-runs-table"):
        template.has_resource_properties(
            "AWS::SSM::Parameter",
            {"Name": f"/civicshield/data/{name}", "Type": "String", "Tier": "Standard"},
        )


def test_no_hidden_compute_or_cost(template: Template) -> None:
    # e.g. autoDeleteObjects would quietly add a custom-resource Lambda
    template.resource_count_is("AWS::Lambda::Function", 0)
    template.resource_count_is("AWS::DynamoDB::GlobalTable", 0)
    for table in template.find_resources("AWS::DynamoDB::Table").values():
        assert "GlobalSecondaryIndexes" not in table["Properties"]
