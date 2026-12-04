"""Synthesize the API and web stacks: HTTP API (not REST), throttling, no CORS,
private bucket behind OAC, uncached /api/*, 7-day logs."""

from __future__ import annotations

import re
from pathlib import Path

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Match, Template

from stacks import apply_tags
from stacks.api_stack import ROUTES, ApiStack
from stacks.web_stack import WebStack

ENV = cdk.Environment(account="123456789012", region="ap-south-1")


@pytest.fixture(scope="module")
def templates() -> tuple[Template, Template]:
    app = cdk.App()
    api = ApiStack(app, "TestApi", env=ENV)
    domain = "abc123.execute-api.ap-south-1.amazonaws.com"
    web = WebStack(app, "TestWeb", env=ENV, api_domain=domain)
    apply_tags(app)
    return Template.from_stack(api), Template.from_stack(web)


def test_http_api_not_rest(templates) -> None:
    api, _ = templates
    api.resource_count_is("AWS::ApiGatewayV2::Api", 1)
    api.resource_count_is("AWS::ApiGateway::RestApi", 0)
    (props,) = [r["Properties"] for r in api.find_resources("AWS::ApiGatewayV2::Api").values()]
    assert props["ProtocolType"] == "HTTP" and "CorsConfiguration" not in props


def test_stage_throttled_with_7_day_access_logs(templates) -> None:
    api, _ = templates
    api.has_resource_properties(
        "AWS::ApiGatewayV2::Stage",
        {
            "StageName": "$default",
            "DefaultRouteSettings": {"ThrottlingBurstLimit": 10, "ThrottlingRateLimit": 5},
            "AccessLogSettings": Match.object_like({"DestinationArn": Match.any_value()}),
        },
    )
    groups = api.find_resources("AWS::Logs::LogGroup")
    assert {g["Properties"]["RetentionInDays"] for g in groups.values()} == {7}


def test_every_handler_route_is_wired(templates) -> None:
    """API Gateway routes == the routes the handler declares (nothing missing or extra)."""
    api, _ = templates
    routes = api.find_resources("AWS::ApiGatewayV2::Route").values()
    keys = {r["Properties"]["RouteKey"] for r in routes}
    assert keys == {f"{m.value} {p}" for p, ms in ROUTES.items() for m in ms}
    source = Path("src/lambdas/api/handler.py").read_text()
    declared = {
        f"{method.upper()} /api{path.replace('<ward_id>', '{ward_id}')}"
        for method, path in re.findall(r'@app\.(get|post)\("([^"]+)"\)', source)
    }
    assert declared == keys


def test_api_function_config_matches_handler(templates) -> None:
    api, _ = templates
    (fn,) = api.find_resources("AWS::Lambda::Function").values()
    env = set(fn["Properties"]["Environment"]["Variables"])
    needed = set(re.findall(r'env\("([A-Z_]+)"\)', Path("src/lambdas/api/handler.py").read_text()))
    assert needed <= env
    assert fn["Properties"]["Architectures"] == ["arm64"] and fn["Properties"]["Timeout"] == 29


def test_api_iam_has_no_wildcards(templates) -> None:
    """Only ses:ListEmailIdentities may use '*' (it has no resource-level permissions)."""
    api, _ = templates
    for policy in api.find_resources("AWS::IAM::Policy").values():
        for st in policy["Properties"]["PolicyDocument"]["Statement"]:
            if st["Resource"] == "*":
                assert st["Action"] == "ses:ListEmailIdentities", st


def test_web_bucket_private_and_served_by_oac(templates) -> None:
    _, web = templates
    web.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "PublicAccessBlockConfiguration": {
                "BlockPublicAcls": True,
                "BlockPublicPolicy": True,
                "IgnorePublicAcls": True,
                "RestrictPublicBuckets": True,
            }
        },
    )
    web.resource_count_is("AWS::CloudFront::OriginAccessControl", 1)
    web.resource_count_is("AWS::CloudFront::CloudFrontOriginAccessIdentity", 0)


def test_distribution_price_class_and_uncached_api(templates) -> None:
    _, web = templates
    (dist,) = web.find_resources("AWS::CloudFront::Distribution").values()
    cfg = dist["Properties"]["DistributionConfig"]
    assert cfg["PriceClass"] == "PriceClass_200"
    (api_behavior,) = cfg["CacheBehaviors"]
    assert api_behavior["PathPattern"] == "/api/*"
    # Managed CachingDisabled policy id
    assert api_behavior["CachePolicyId"] == "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
    assert cfg["DefaultCacheBehavior"]["ViewerProtocolPolicy"] == "redirect-to-https"
