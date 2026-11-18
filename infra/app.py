"""CivicShield CDK app. Run through tasks.py (synth / deploy-data), never directly."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# src/ holds the `shared` package (constants, artifact key) used by the stacks too.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import aws_cdk as cdk  # noqa: E402

from stacks import REGION, apply_tags  # noqa: E402
from stacks.api_stack import ApiStack  # noqa: E402
from stacks.data_stack import DataStack  # noqa: E402
from stacks.ml_stack import MlStack  # noqa: E402
from stacks.pipeline_stack import PipelineStack  # noqa: E402
from stacks.web_stack import WebStack  # noqa: E402

app = cdk.App()
env = cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=REGION)

DataStack(
    app,
    "CivicShield-Data",
    env=env,
    description="CivicShield data layer: S3 data bucket, DynamoDB WardRisk/CycleRuns, SSM config",
)

MlStack(
    app,
    "CivicShield-ML",
    env=env,
    description="CivicShield ML: SageMaker serverless endpoint civicshield-flood-xgb",
)

PipelineStack(
    app,
    "CivicShield-Pipeline",
    env=env,
    description="CivicShield pipeline: IoT ingest, PredictCycle (Step Functions Express), "
    "scheduler, SNS alerts",
)

api = ApiStack(
    app,
    "CivicShield-Api",
    env=env,
    description="CivicShield HTTP API + api Lambda",
)

# Dashboard hosting. Default "vercel": Vercel serves web/ and proxies /api/* to the
# HTTP API (web/vercel.json), because CloudFront needs AWS account verification on
# this account. Once verified, `-c hosting=cloudfront` adds the all-AWS web stack
# (private S3 + CloudFront OAC), already written and tested.
if app.node.try_get_context("hosting") == "cloudfront":
    WebStack(
        app,
        "CivicShield-Web",
        env=env,
        api_domain=api.api_domain,
        description="CivicShield dashboard: private S3 + CloudFront (OAC), /api/* to the HTTP API",
    )

apply_tags(app)
app.synth()
