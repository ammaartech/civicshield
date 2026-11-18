"""Data stack: S3 data bucket, DynamoDB tables, SSM parameters.

Cost notes
- S3: SSE-S3 (free), no versioning, raw/ expires after 14 days.
- DynamoDB: on-demand (no idle cost) with TTL, so old items delete themselves for free.
- SSM: Standard-tier String parameters (free).
- No autoDeleteObjects: it would add a custom-resource Lambda. `tasks.py destroy`
  empties the bucket before `cdk destroy` instead.

WardRisk access pattern (Section 5.2): history items use PK ward_id=<WARD>,
SK ts=<ISO-8601>. Each cycle also overwrites ward_id="LATEST#<WARD>", ts="LATEST",
so the dashboard reads all 30 current values with one BatchGetItem. A GSI was
rejected: it would bill every write twice and store every item twice, just to
serve a read that 30 small overwrites already serve.

CycleRuns: PK pk="CYCLE", SK cycle_id (sortable ISO timestamp). The latest run
is one Query with ScanIndexForward=False, Limit=1. At one write per 15 minutes a
single partition is far below any throughput limit.
"""

from __future__ import annotations

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_dynamodb as ddb
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_ssm as ssm
from constructs import Construct

from . import SSM_PREFIX, data_bucket_name

RAW_RETENTION_DAYS = 14


class DataStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.bucket = s3.Bucket(
            self,
            "DataBucket",
            bucket_name=data_bucket_name(self.account),
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            versioned=False,
            removal_policy=RemovalPolicy.DESTROY,
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="expire-raw",
                    prefix="raw/",
                    expiration=Duration.days(RAW_RETENTION_DAYS),
                ),
                s3.LifecycleRule(
                    id="abort-incomplete-uploads",
                    abort_incomplete_multipart_upload_after=Duration.days(1),
                ),
            ],
        )

        self.ward_risk = ddb.Table(
            self,
            "WardRiskTable",
            table_name="WardRisk",
            partition_key=ddb.Attribute(name="ward_id", type=ddb.AttributeType.STRING),
            sort_key=ddb.Attribute(name="ts", type=ddb.AttributeType.STRING),
            billing_mode=ddb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            removal_policy=RemovalPolicy.DESTROY,
        )

        self.cycle_runs = ddb.Table(
            self,
            "CycleRunsTable",
            table_name="CycleRuns",
            partition_key=ddb.Attribute(name="pk", type=ddb.AttributeType.STRING),
            sort_key=ddb.Attribute(name="cycle_id", type=ddb.AttributeType.STRING),
            billing_mode=ddb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            removal_policy=RemovalPolicy.DESTROY,
        )

        params = {
            "bucket-name": self.bucket.bucket_name,
            "ward-risk-table": self.ward_risk.table_name,
            "cycle-runs-table": self.cycle_runs.table_name,
        }
        for name, value in params.items():
            ssm.StringParameter(
                self,
                f"Param-{name}",
                parameter_name=f"{SSM_PREFIX}/data/{name}",
                string_value=value,
                tier=ssm.ParameterTier.STANDARD,
            )
            CfnOutput(self, f"Out-{name}", value=value)
