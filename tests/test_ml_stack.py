"""Synthesize the ML stack: serverless only, least privilege, managed logs."""

from __future__ import annotations

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Match, Template

from stacks import apply_tags
from stacks.ml_stack import MlStack

ACCOUNT = "123456789012"


def _template(**context: str) -> Template:
    app = cdk.App(context=context)
    stack = MlStack(app, "TestML", env=cdk.Environment(account=ACCOUNT, region="ap-south-1"))
    apply_tags(app)
    return Template.from_stack(stack)


@pytest.fixture(scope="module")
def template() -> Template:
    return _template()


def test_endpoint_is_serverless_never_instance_backed(template: Template) -> None:
    configs = template.find_resources("AWS::SageMaker::EndpointConfig")
    assert len(configs) == 1
    (variant,) = next(iter(configs.values()))["Properties"]["ProductionVariants"]
    assert variant["ServerlessConfig"] == {"MemorySizeInMB": 1024, "MaxConcurrency": 2}
    assert "InstanceType" not in variant and "InitialInstanceCount" not in variant
    template.has_resource_properties(
        "AWS::SageMaker::Endpoint", {"EndpointName": "civicshield-flood-xgb"}
    )


def test_memory_is_configurable() -> None:
    t = _template(ml_memory="2048")
    variant = next(iter(t.find_resources("AWS::SageMaker::EndpointConfig").values()))["Properties"][
        "ProductionVariants"
    ][0]
    assert variant["ServerlessConfig"]["MemorySizeInMB"] == 2048


def test_model_uses_aws_xgboost_image_and_hashed_artifact(template: Template) -> None:
    template.has_resource_properties(
        "AWS::SageMaker::Model",
        {
            "PrimaryContainer": {
                "Image": "720646828776.dkr.ecr.ap-south-1.amazonaws.com/sagemaker-xgboost:1.7-1",
                "ModelDataUrl": Match.string_like_regexp(
                    rf"^s3://civicshield-data-{ACCOUNT}/models/flood-xgb-[0-9a-f]{{12}}/model\.tar\.gz$"
                ),
                "Mode": "SingleModel",
            },
            "Tags": Match.array_with([{"Key": "project", "Value": "civicshield"}]),
        },
    )


def test_endpoint_log_group_has_7_day_retention(template: Template) -> None:
    template.has_resource_properties(
        "AWS::Logs::LogGroup",
        {"LogGroupName": "/aws/sagemaker/Endpoints/civicshield-flood-xgb", "RetentionInDays": 7},
    )


def test_only_documented_wildcards(template: Template) -> None:
    """The only '*' resource allowed is ecr:GetAuthorizationToken (AWS requires it)."""
    for policy in template.find_resources("AWS::IAM::Policy").values():
        for st in policy["Properties"]["PolicyDocument"]["Statement"]:
            if st["Resource"] == "*":
                assert st["Action"] == "ecr:GetAuthorizationToken", st


def test_ssm_parameters(template: Template) -> None:
    for name in ("ml/endpoint-name", "ml/model-s3-key", "ml/training-role-arn"):
        template.has_resource_properties(
            "AWS::SSM::Parameter", {"Name": f"/civicshield/{name}", "Tier": "Standard"}
        )
