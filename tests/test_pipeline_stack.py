"""Synthesize the pipeline stack and check the cost/security rules from CLAUDE.md."""

from __future__ import annotations

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Match, Template

from stacks import apply_tags
from stacks.pipeline_stack import PipelineStack

ACCOUNT = "123456789012"
ALLOWED_WILDCARDS = {
    "iot:DescribeEndpoint",  # no resource-level permissions
    "ses:ListEmailIdentities",  # no resource-level permissions
    # Step Functions log delivery to CloudWatch Logs (vended logs) requires "*":
    "logs:CreateLogDelivery",
    "logs:GetLogDelivery",
    "logs:UpdateLogDelivery",
    "logs:DeleteLogDelivery",
    "logs:ListLogDeliveries",
    "logs:PutResourcePolicy",
    "logs:DescribeResourcePolicies",
    "logs:DescribeLogGroups",
}


@pytest.fixture(scope="module")
def template() -> Template:
    app = cdk.App()
    stack = PipelineStack(
        app, "TestPipeline", env=cdk.Environment(account=ACCOUNT, region="ap-south-1")
    )
    apply_tags(app)
    return Template.from_stack(stack)


def test_state_machine_is_express_with_logging(template: Template) -> None:
    template.has_resource_properties(
        "AWS::StepFunctions::StateMachine",
        {
            "StateMachineType": "EXPRESS",
            "LoggingConfiguration": Match.object_like({"Level": "ALL"}),
        },
    )


def test_every_log_group_keeps_7_days(template: Template) -> None:
    groups = template.find_resources("AWS::Logs::LogGroup")
    assert len(groups) == 9  # 7 Lambdas + state machine + IoT rule errors
    assert {g["Properties"]["RetentionInDays"] for g in groups.values()} == {7}


def test_lambdas_are_arm64_py312_without_vpc(template: Template) -> None:
    fns = template.find_resources("AWS::Lambda::Function")
    assert len(fns) == 7
    for fn in fns.values():
        p = fn["Properties"]
        assert p["Architectures"] == ["arm64"] and p["Runtime"] == "python3.12"
        assert "VpcConfig" not in p and p["Timeout"] <= 60 and p["MemorySize"] == 256
        assert "LoggingConfig" in p  # explicit 7-day log group
    template.resource_count_is("AWS::Lambda::EventSourceMapping", 0)


def test_schedule_is_disabled_by_default(template: Template) -> None:
    template.has_resource_properties(
        "AWS::Scheduler::Schedule",
        {"State": "DISABLED", "ScheduleExpression": "rate(15 minutes)"},
    )


def test_iot_rule_and_scoped_policy(template: Template) -> None:
    template.has_resource_properties(
        "AWS::IoT::TopicRule",
        {"TopicRulePayload": Match.object_like(
            {"Sql": Match.string_like_regexp("FROM 'civicshield/sensors/\\+'")}
        )},
    )  # fmt: skip
    policy = next(iter(template.find_resources("AWS::IoT::Policy").values()))
    resources = [s["Resource"] for s in policy["Properties"]["PolicyDocument"]["Statement"]]
    assert all("civicshield" in str(r) for r in resources)


def test_no_forbidden_services(template: Template) -> None:
    for forbidden in ("AWS::Kinesis::Stream", "AWS::EC2::NatGateway", "AWS::EC2::Instance",
                      "AWS::Lambda::Alias"):  # fmt: skip
        template.resource_count_is(forbidden, 0)


def test_only_documented_wildcards(template: Template) -> None:
    for policy in template.find_resources("AWS::IAM::Policy").values():
        for st in policy["Properties"]["PolicyDocument"]["Statement"]:
            if st["Resource"] == "*":
                actions = st["Action"] if isinstance(st["Action"], list) else [st["Action"]]
                assert set(actions) <= ALLOWED_WILDCARDS, actions


def test_each_function_gets_the_config_its_handler_reads(template: Template) -> None:
    """Every env var a handler reads with env(...) must be set on that function."""
    import re
    from pathlib import Path

    fns = {
        f["Properties"]["FunctionName"]: f["Properties"]["Environment"]["Variables"]
        for f in template.find_resources("AWS::Lambda::Function").values()
    }
    for handler in Path("src/lambdas").glob("*/handler.py"):
        needed = set(re.findall(r'env\("([A-Z_]+)"\)', handler.read_text()))
        name = "civicshield-" + handler.parent.name.replace("_", "-")
        if name not in fns:  # lives in another stack (api); checked there
            continue
        assert needed <= set(fns[name]), (name, needed - set(fns[name]))
