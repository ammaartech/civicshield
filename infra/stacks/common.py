"""Building blocks shared by the stacks that run Lambdas (pipeline, api).

Every function: Python 3.12 on arm64 (Graviton), its own IAM role, an explicit
7-day log group, the shared + Powertools layers, and no VPC.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import jsii
from aws_cdk import BundlingOptions, DockerImage, Duration, ILocalBundling, RemovalPolicy
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from constructs import Construct

ROOT = Path(__file__).resolve().parents[2]
LAMBDAS = ROOT / "src" / "lambdas"
SHARED = ROOT / "src" / "shared"

# AWS-published Powertools for AWS Lambda (Python) v3 layer, arm64 / Python 3.12.
# Latest version from SSM /aws/service/powertools/python/arm64/python3.12/latest.
POWERTOOLS_LAYER = (
    "arn:aws:lambda:{region}:017000801446:layer:AWSLambdaPowertoolsPythonV3-python312-arm64:43"
)


@jsii.implements(ILocalBundling)
class _CopySharedPackage:
    """Builds the shared layer without Docker: copies src/shared to python/shared,
    the layout Lambda expects for Python layers."""

    def try_bundle(self, output_dir: str, *_args: Any, **_kwargs: Any) -> bool:
        shutil.copytree(
            SHARED,
            Path(output_dir) / "python" / "shared",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            dirs_exist_ok=True,
        )
        return True


def layers(scope: Construct, region: str) -> list[lambda_.ILayerVersion]:
    shared = lambda_.LayerVersion(
        scope,
        "SharedLayer",
        code=lambda_.Code.from_asset(
            str(SHARED),
            bundling=BundlingOptions(
                # Never pulled: local bundling always succeeds. CDK requires an image.
                image=DockerImage.from_registry("public.ecr.aws/sam/build-python3.12"),
                local=_CopySharedPackage(),
            ),
        ),
        compatible_runtimes=[lambda_.Runtime.PYTHON_3_12],
        compatible_architectures=[lambda_.Architecture.ARM_64],
        description="CivicShield shared code: constants, features, routing, alerts, model",
    )
    powertools = lambda_.LayerVersion.from_layer_version_arn(
        scope, "Powertools", POWERTOOLS_LAYER.format(region=region)
    )
    return [shared, powertools]


def python_function(
    scope: Construct,
    name: str,
    *,
    timeout: int,
    layers: list[lambda_.ILayerVersion],
    environment: dict[str, str],
    memory: int = 256,
) -> lambda_.Function:
    """src/lambdas/<name>/handler.py as `civicshield-<name>`."""
    log_group = logs.LogGroup(
        scope,
        f"{name}-logs",
        log_group_name=f"/aws/lambda/civicshield-{name.replace('_', '-')}",
        retention=logs.RetentionDays.ONE_WEEK,
        removal_policy=RemovalPolicy.DESTROY,
    )
    return lambda_.Function(
        scope,
        f"Fn-{name}",
        function_name=f"civicshield-{name.replace('_', '-')}",
        runtime=lambda_.Runtime.PYTHON_3_12,
        architecture=lambda_.Architecture.ARM_64,
        handler="handler.handler",
        code=lambda_.Code.from_asset(
            str(LAMBDAS / name), exclude=["__pycache__", "*.pyc", "__init__.py"]
        ),
        memory_size=memory,
        timeout=Duration.seconds(timeout),
        layers=layers,
        log_group=log_group,
        environment={
            "POWERTOOLS_SERVICE_NAME": name,
            "POWERTOOLS_METRICS_NAMESPACE": "CivicShield",
            "POWERTOOLS_LOG_LEVEL": "INFO",
            **environment,
        },
    )
