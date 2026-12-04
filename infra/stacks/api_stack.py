"""API stack: API Gateway HTTP API + one `api` Lambda (routes inside).

Cost notes
- HTTP API, not REST API: ~70% cheaper per request (USD 1.00 vs 3.50 per million
  in ap-south-1), lower latency, and enough features (throttling, Lambda proxy).
- One Lambda for all routes: one cold start to warm, one log group, one role.
- Throttling on the $default stage: 10 rps burst, 5 rps steady (CLAUDE.md 7).
- No CORS: browsers reach the API through the dashboard host's /api/* proxy
  (Vercel, or CloudFront with the opt-in web stack), on the same origin as the
  dashboard, so cross-origin calls are simply refused.

The pipeline's resources are referenced by their fixed names (no cross-stack
exports), so stacks can be updated independently.
"""

from __future__ import annotations

from typing import Any

from aws_cdk import CfnOutput, RemovalPolicy, Stack
from aws_cdk import aws_apigatewayv2 as apigw
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_iam as iam
from aws_cdk import aws_logs as logs
from constructs import Construct

from . import SSM_PREFIX, data_bucket_name
from .common import layers, python_function

DEMO_KEY_PARAM = f"{SSM_PREFIX}/api/demo-key"
STATE_MACHINE = "civicshield-predict-cycle"
SIMULATE_FUNCTION = "civicshield-simulate-scenario"
MODEL_FUNCTION = "civicshield-invoke-model"
THROTTLE = apigw.ThrottleSettings(burst_limit=10, rate_limit=5)
ROUTES = {
    "/api/wards": [apigw.HttpMethod.GET],
    "/api/wards/{ward_id}": [apigw.HttpMethod.GET],
    "/api/hospitals": [apigw.HttpMethod.GET],
    "/api/cycles/latest": [apigw.HttpMethod.GET],
    "/api/alerts": [apigw.HttpMethod.GET],
    "/api/route": [apigw.HttpMethod.POST],
    "/api/subscribe": [apigw.HttpMethod.POST],
    "/api/warm": [apigw.HttpMethod.POST],
    "/api/cycle/run": [apigw.HttpMethod.POST],
    "/api/simulate": [apigw.HttpMethod.POST],
}


class ApiStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs: Any) -> None:
        super().__init__(scope, construct_id, **kwargs)
        region, account = self.region, self.account
        bucket = data_bucket_name(account)
        table = f"arn:aws:dynamodb:{region}:{account}:table"
        state_machine_arn = f"arn:aws:states:{region}:{account}:stateMachine:{STATE_MACHINE}"
        ses_identities = f"arn:aws:ses:{region}:{account}:identity/*"

        fn = python_function(
            self,
            "api",
            timeout=29,  # API Gateway's own integration limit is 30 s
            layers=layers(self, region),
            environment={
                "BUCKET": bucket,
                "WARD_RISK_TABLE": "WardRisk",
                "CYCLE_RUNS_TABLE": "CycleRuns",
                "STATE_MACHINE_ARN": state_machine_arn,
                "SIMULATE_FUNCTION": SIMULATE_FUNCTION,
                "MODEL_FUNCTION": MODEL_FUNCTION,
                "DEMO_KEY_PARAM": DEMO_KEY_PARAM,
            },
        )
        for statement in (
            iam.PolicyStatement(
                actions=["s3:GetObject"],
                resources=[
                    f"arn:aws:s3:::{bucket}/static/{name}"
                    for name in ("wards.json", "hospitals.json", "graph.json", "cells.json")
                ],
            ),
            # One-click simulate waits for the readings to land (list, no reads).
            iam.PolicyStatement(
                actions=["s3:ListBucket"],
                resources=[f"arn:aws:s3:::{bucket}"],
                conditions={"StringLike": {"s3:prefix": ["processed/sensors/latest/*"]}},
            ),
            iam.PolicyStatement(
                actions=["dynamodb:BatchGetItem", "dynamodb:GetItem", "dynamodb:Query"],
                resources=[f"{table}/WardRisk"],
            ),
            iam.PolicyStatement(actions=["dynamodb:Query"], resources=[f"{table}/CycleRuns"]),
            # Subscribe = SES sends a verification link (tags need TagResource).
            iam.PolicyStatement(
                actions=["ses:CreateEmailIdentity", "ses:TagResource"], resources=[ses_identities]
            ),
            # ListEmailIdentities has no resource-level permissions: AWS requires "*".
            iam.PolicyStatement(actions=["ses:ListEmailIdentities"], resources=["*"]),
            # Road routes (AWS Location Service v2: a provider ARN, no resource to create).
            iam.PolicyStatement(
                actions=["geo-routes:CalculateRoutes"],
                resources=[f"arn:aws:geo-routes:{region}::provider/default"],
            ),
            iam.PolicyStatement(
                actions=["states:StartSyncExecution"], resources=[state_machine_arn]
            ),
            iam.PolicyStatement(
                actions=["lambda:InvokeFunction"],
                resources=[
                    f"arn:aws:lambda:{region}:{account}:function:{name}"
                    for name in (SIMULATE_FUNCTION, MODEL_FUNCTION)
                ],
            ),
            # SecureString under the AWS-managed aws/ssm key: its key policy already
            # allows use via SSM by principals in this account, so no kms:* is needed.
            iam.PolicyStatement(
                actions=["ssm:GetParameter"],
                resources=[f"arn:aws:ssm:{region}:{account}:parameter{DEMO_KEY_PARAM}"],
            ),
        ):
            fn.add_to_role_policy(statement)

        self.http_api = apigw.HttpApi(
            self,
            "HttpApi",
            api_name="civicshield-api",
            description="CivicShield dashboard API (served via the dashboard host's /api/* proxy)",
            create_default_stage=False,
        )
        access_logs = logs.LogGroup(
            self,
            "AccessLogs",
            log_group_name="/aws/apigateway/civicshield-api",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )
        stage = apigw.HttpStage(
            self,
            "DefaultStage",
            http_api=self.http_api,
            stage_name="$default",
            auto_deploy=True,
            throttle=THROTTLE,
        )
        # Access logs (JSON, 7-day retention). Set on the L1 stage: API Gateway writes
        # to the group through its service-linked role, so no extra IAM role is needed.
        stage.node.default_child.add_property_override(
            "AccessLogSettings",
            {
                "DestinationArn": access_logs.log_group_arn,
                "Format": (
                    '{"requestId":"$context.requestId","ip":"$context.identity.sourceIp",'
                    '"time":"$context.requestTime","method":"$context.httpMethod",'
                    '"path":"$context.path","status":"$context.status",'
                    '"latencyMs":"$context.responseLatency"}'
                ),
            },
        )
        integration = integrations.HttpLambdaIntegration("ApiIntegration", fn)
        for path, methods in ROUTES.items():
            self.http_api.add_routes(path=path, methods=methods, integration=integration)

        self.api_domain = f"{self.http_api.api_id}.execute-api.{region}.amazonaws.com"
        CfnOutput(self, "ApiDomain", value=self.api_domain)
        CfnOutput(self, "ApiUrl", value=f"https://{self.api_domain}/api/wards")
