"""ML stack: SageMaker model + SERVERLESS endpoint config + endpoint (Option B).

Cost notes
- Serverless Inference bills only per request (memory x duration). Idle = USD 0,
  unlike a real-time endpoint (~USD 0.06/h for the smallest instance, around the clock).
- One batched request per cycle (30 wards in one CSV body).
- MaxConcurrency 2: the pipeline makes one call per cycle; 2 leaves room for a
  manual demo invoke without throttling, while capping worst-case spend.
- Memory: 1024 MB, chosen by benchmark (2048 MB was ~70 ms faster warm at about the
  same cost per call; both far inside the 60 s pipeline timeout). Override: `-c ml_memory=2048`.
- The endpoint's log group is created here with 7-day retention, before the
  endpoint, so SageMaker never creates an unmanaged never-expiring one.

The model artifact is content-addressed (shared.artifacts.model_s3_key), so
retraining yields a new key -> new CfnModel -> new endpoint config -> in-place
endpoint update. `py tasks.py deploy-ml` uploads the artifact before deploying.
"""

from __future__ import annotations

from pathlib import Path

from aws_cdk import CfnOutput, RemovalPolicy, Stack
from aws_cdk import aws_iam as iam
from aws_cdk import aws_logs as logs
from aws_cdk import aws_sagemaker as sm
from aws_cdk import aws_ssm as ssm
from constructs import Construct

from shared.artifacts import model_s3_key
from shared.constants import ENDPOINT_NAME, MODEL_FILE

from . import SSM_PREFIX, data_bucket_name

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "src" / "shared" / "model" / MODEL_FILE

# AWS-managed SageMaker XGBoost image, ap-south-1 registry (from the SageMaker
# Python SDK's image_uri_config/xgboost.json). Same version as local training.
XGB_REGISTRY = "720646828776"
XGB_REPO = "sagemaker-xgboost"
XGB_VERSION = "1.7-1"
DEFAULT_MEMORY_MB = 1024  # benchmarked vs 2048: see docs/report_notes.md (ML: serving)
MAX_CONCURRENCY = 2


class MlStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        bucket = data_bucket_name(self.account)
        model_key = model_s3_key(MODEL_PATH.read_bytes())
        memory = int(self.node.try_get_context("ml_memory") or DEFAULT_MEMORY_MB)
        image = f"{XGB_REGISTRY}.dkr.ecr.{self.region}.amazonaws.com/{XGB_REPO}:{XGB_VERSION}"
        repo_arn = f"arn:aws:ecr:{self.region}:{XGB_REGISTRY}:repository/{XGB_REPO}"

        log_group = logs.LogGroup(
            self,
            "EndpointLogs",
            log_group_name=f"/aws/sagemaker/Endpoints/{ENDPOINT_NAME}",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # ---------------------------------------------------------- inference role
        role = iam.Role(
            self,
            "InferenceRole",
            assumed_by=iam.ServicePrincipal("sagemaker.amazonaws.com"),
            description="CivicShield serverless endpoint: read model artifact, pull image, log",
        )
        role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:GetObject"],
                resources=[f"arn:aws:s3:::{bucket}/{model_key}"],
            )
        )
        _add_image_pull(role, repo_arn)
        role.add_to_policy(
            iam.PolicyStatement(
                actions=["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"],
                resources=[log_group.log_group_arn],
            )
        )

        # ---------------------------------------------------------- model + endpoint
        model = sm.CfnModel(
            self,
            "FloodModel",
            execution_role_arn=role.role_arn,
            primary_container=sm.CfnModel.ContainerDefinitionProperty(
                image=image,
                model_data_url=f"s3://{bucket}/{model_key}",
                mode="SingleModel",
            ),
        )
        # The role's policy must exist before SageMaker validates access.
        model.node.add_dependency(role)

        config = sm.CfnEndpointConfig(
            self,
            "ServerlessConfig",
            production_variants=[
                sm.CfnEndpointConfig.ProductionVariantProperty(
                    variant_name="AllTraffic",
                    model_name=model.attr_model_name,
                    serverless_config=sm.CfnEndpointConfig.ServerlessConfigProperty(
                        memory_size_in_mb=memory, max_concurrency=MAX_CONCURRENCY
                    ),
                )
            ],
        )

        endpoint = sm.CfnEndpoint(
            self,
            "Endpoint",
            endpoint_name=ENDPOINT_NAME,
            endpoint_config_name=config.attr_endpoint_config_name,
        )
        endpoint.node.add_dependency(log_group)
        self.endpoint_name = ENDPOINT_NAME
        self.endpoint_arn = (
            f"arn:aws:sagemaker:{self.region}:{self.account}:endpoint/{ENDPOINT_NAME}"
        )

        # ---------------------------------------------------------- training role
        # Used only by ml/launch_training_job.py, which refuses to launch while the
        # account's training quotas are 0 (they are; see docs/report_notes.md).
        training_role = iam.Role(
            self,
            "TrainingRole",
            assumed_by=iam.ServicePrincipal("sagemaker.amazonaws.com"),
            description="CivicShield SageMaker training job (script mode, spot)",
        )
        training_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:GetObject"],
                resources=[
                    f"arn:aws:s3:::{bucket}/processed/training/*",
                    f"arn:aws:s3:::{bucket}/models/training/source/*",
                ],
            )
        )
        training_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:ListBucket"],
                resources=[f"arn:aws:s3:::{bucket}"],
                conditions={"StringLike": {"s3:prefix": ["processed/training/*"]}},
            )
        )
        training_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:PutObject"],
                resources=[f"arn:aws:s3:::{bucket}/models/training/output/*"],
            )
        )
        _add_image_pull(training_role, repo_arn)
        training_role.add_to_policy(
            iam.PolicyStatement(
                actions=["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents",
                         "logs:DescribeLogStreams"],  # fmt: skip
                resources=[
                    f"arn:aws:logs:{self.region}:{self.account}:log-group:/aws/sagemaker/TrainingJobs*"
                ],
            )
        )

        for name, value in {
            "ml/endpoint-name": ENDPOINT_NAME,
            "ml/model-s3-key": model_key,
            "ml/training-role-arn": training_role.role_arn,
        }.items():
            ssm.StringParameter(
                self,
                f"Param-{name.replace('/', '-')}",
                parameter_name=f"{SSM_PREFIX}/{name}",
                string_value=value,
                tier=ssm.ParameterTier.STANDARD,
            )
        CfnOutput(self, "EndpointName", value=ENDPOINT_NAME)
        CfnOutput(self, "ModelKey", value=model_key)
        CfnOutput(self, "MemoryMB", value=str(memory))


def _add_image_pull(role: iam.Role, repo_arn: str) -> None:
    role.add_to_policy(
        iam.PolicyStatement(
            actions=["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer",
                     "ecr:BatchCheckLayerAvailability"],  # fmt: skip
            resources=[repo_arn],
        )
    )
    # GetAuthorizationToken has no resource-level permissions: AWS requires "*".
    role.add_to_policy(iam.PolicyStatement(actions=["ecr:GetAuthorizationToken"], resources=["*"]))
