"""Monitoring stack (dashboard + alarms) and a cdk-nag gate over every stack."""

from __future__ import annotations

import aws_cdk as cdk
from aws_cdk.assertions import Annotations, Match, Template
from cdk_nag import AwsSolutionsChecks

from stacks import apply_tags
from stacks.api_stack import ApiStack
from stacks.data_stack import DataStack
from stacks.ml_stack import MlStack
from stacks.monitoring_stack import MonitoringStack
from stacks.nag import suppress
from stacks.pipeline_stack import PipelineStack

ENV = cdk.Environment(account="123456789012", region="ap-south-1")


def _app() -> tuple[cdk.App, list[cdk.Stack]]:
    app = cdk.App()
    api = ApiStack(app, "CivicShield-Api", env=ENV)
    stacks = [
        DataStack(app, "CivicShield-Data", env=ENV),
        MlStack(app, "CivicShield-ML", env=ENV),
        PipelineStack(app, "CivicShield-Pipeline", env=ENV),
        api,
        MonitoringStack(app, "CivicShield-Monitoring", env=ENV, api_id=api.http_api.api_id),
    ]
    for s in stacks:
        suppress(s)
    apply_tags(app)
    cdk.Aspects.of(app).add(AwsSolutionsChecks())
    return app, stacks


def test_alarms_email_the_alert_topic() -> None:
    _, stacks = _app()
    t = Template.from_stack(stacks[-1])
    t.resource_count_is("AWS::CloudWatch::Alarm", 2)
    t.resource_count_is("AWS::CloudWatch::Dashboard", 1)
    t.has_resource_properties(
        "AWS::CloudWatch::Alarm",
        {
            "AlarmName": "civicshield-cyclefailed",
            "AlarmActions": [Match.string_like_regexp("civicshield-alerts")],
            "TreatMissingData": "notBreaching",
        },
    )


def test_alert_topic_lets_cloudwatch_publish() -> None:
    _, stacks = _app()
    Template.from_stack(stacks[2]).has_resource_properties(
        "AWS::SNS::TopicPolicy",
        {"PolicyDocument": {"Statement": Match.array_with([Match.object_like({
            "Principal": {"Service": "cloudwatch.amazonaws.com"}, "Effect": "Allow"})])}},
    )  # fmt: skip


def test_cdk_nag_has_no_unsuppressed_findings() -> None:
    _, stacks = _app()
    for stack in stacks:
        nag = Match.string_like_regexp("AwsSolutions-.*")
        errors = Annotations.from_stack(stack).find_error("*", nag)
        assert errors == [], [e.entry.data for e in errors][:3]
