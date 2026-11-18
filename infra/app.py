"""CivicShield CDK app. Run through tasks.py (synth / deploy-data), never directly."""

from __future__ import annotations

import os

import aws_cdk as cdk

from stacks import REGION, apply_tags
from stacks.data_stack import DataStack

app = cdk.App()
env = cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=REGION)

DataStack(
    app,
    "CivicShield-Data",
    env=env,
    description="CivicShield data layer: S3 data bucket, DynamoDB WardRisk/CycleRuns, SSM config",
)

apply_tags(app)
app.synth()
