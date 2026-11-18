"""Pipeline stack: IoT ingest, the PredictCycle state machine, scheduler, alerts.

  IoT Core rule 'civicshield/sensors/+' -> Lambda ingest_sensor -> S3
  EventBridge Scheduler (rate 15 min, DISABLED by default) -> Step Functions EXPRESS
  PredictCycle: fetch_weather -> build_features -> invoke_model -> accessibility
                -> persist_and_alert; retries with backoff on every task, and any
                failure -> SNS failure notification -> Fail.
  simulate_scenario Lambda: publishes simulated sensor readings to IoT Core (the
  demo's software-only stand-in for field sensors).

Cost notes
- Express workflow: billed per request + GB-s (~USD 0.000001/cycle), not per
  state transition like Standard (25x cheaper at this shape).
- IoT Core Rule -> Lambda instead of Kinesis: no shard-hours, pay per message.
- arm64 Lambdas, 256 MB, tight timeouts, no VPC (so no NAT Gateway).
- Every log group is created here with 7-day retention (Lambda, Step Functions,
  IoT rule errors), so nothing is kept forever.
- Scheduler is DISABLED until `py tasks.py demo-on`.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import jsii
from aws_cdk import (
    BundlingOptions,
    CfnOutput,
    DockerImage,
    Duration,
    ILocalBundling,
    RemovalPolicy,
    Stack,
)
from aws_cdk import aws_iam as iam
from aws_cdk import aws_iot as iot
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_scheduler as scheduler
from aws_cdk import aws_sns as sns
from aws_cdk import aws_ssm as ssm
from aws_cdk import aws_stepfunctions as sfn
from aws_cdk import aws_stepfunctions_tasks as tasks
from constructs import Construct

from shared.constants import ENDPOINT_NAME

from . import SSM_PREFIX, data_bucket_name

ROOT = Path(__file__).resolve().parents[2]
LAMBDAS = ROOT / "src" / "lambdas"
SHARED = ROOT / "src" / "shared"
DEVICE_CSR = ROOT / "simulator" / "device.csr"  # public CSR, committed (iot_setup.py)

# AWS-published Powertools for AWS Lambda (Python) v3 layer, arm64 / Python 3.12.
# Latest version from SSM /aws/service/powertools/python/arm64/python3.12/latest.
POWERTOOLS_LAYER = (
    "arn:aws:lambda:{region}:017000801446:layer:AWSLambdaPowertoolsPythonV3-python312-arm64:43"
)
THING_NAME = "civicshield-sensor-sim"
TOPIC_FILTER = "civicshield/sensors/+"
SCHEDULE_NAME = "civicshield-predict-cycle"
STATE_MACHINE_NAME = "civicshield-predict-cycle"
TOPIC_NAME = "civicshield-alerts"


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


class PipelineStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs: Any) -> None:
        super().__init__(scope, construct_id, **kwargs)
        self.bucket = data_bucket_name(self.account)
        self.bucket_arn = f"arn:aws:s3:::{self.bucket}"
        table_arn = f"arn:aws:dynamodb:{self.region}:{self.account}:table"

        self.shared_layer = lambda_.LayerVersion(
            self,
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
        self.powertools = lambda_.LayerVersion.from_layer_version_arn(
            self, "Powertools", POWERTOOLS_LAYER.format(region=self.region)
        )

        # ------------------------------------------------------------------ alerts
        self.topic = sns.Topic(
            self, "AlertsTopic", topic_name=TOPIC_NAME, display_name="CivicShield", enforce_ssl=True
        )

        # ------------------------------------------------------------------ functions
        ingest = self.function("ingest_sensor", timeout=10)
        self._read(ingest, "static/wards.json")
        self._write(ingest, "raw/sensors/*", "processed/sensors/latest/*")

        simulate = self.function("simulate_scenario", timeout=20)
        self._read(simulate, "static/wards.json")
        simulate.add_to_role_policy(iam.PolicyStatement(
            actions=["iot:Publish"],
            resources=[f"arn:aws:iot:{self.region}:{self.account}:topic/civicshield/sensors/*"],
        ))  # fmt: skip
        # DescribeEndpoint has no resource-level permissions: AWS requires "*".
        simulate.add_to_role_policy(
            iam.PolicyStatement(actions=["iot:DescribeEndpoint"], resources=["*"])
        )

        weather = self.function("fetch_weather", timeout=20)
        self._read(weather, "static/wards.json", "processed/weather/last_good.json")
        self._write(weather, "raw/weather/*", "processed/weather/last_good.json")

        features = self.function("build_features", timeout=15)
        self._read(features, "static/wards.json", "processed/sensors/latest/*")
        features.add_to_role_policy(iam.PolicyStatement(
            actions=["s3:ListBucket"],
            resources=[self.bucket_arn],
            conditions={"StringLike": {"s3:prefix": ["processed/sensors/latest/*"]}},
        ))  # fmt: skip

        model = self.function(
            "invoke_model", timeout=60, environment={"ENDPOINT_NAME": ENDPOINT_NAME}
        )
        model.add_to_role_policy(iam.PolicyStatement(
            actions=["sagemaker:InvokeEndpoint"],
            resources=[f"arn:aws:sagemaker:{self.region}:{self.account}:endpoint/{ENDPOINT_NAME}"],
        ))  # fmt: skip

        access = self.function("accessibility", timeout=10)
        self._read(access, "static/graph.json", "static/hospitals.json")

        persist = self.function(
            "persist_and_alert",
            timeout=20,
            environment={
                "WARD_RISK_TABLE": "WardRisk",
                "CYCLE_RUNS_TABLE": "CycleRuns",
                "TOPIC_ARN": self.topic.topic_arn,
            },
        )
        self._read(persist, "static/wards.json")
        persist.add_to_role_policy(iam.PolicyStatement(
            actions=["dynamodb:BatchGetItem", "dynamodb:BatchWriteItem", "dynamodb:PutItem"],
            resources=[f"{table_arn}/WardRisk"],
        ))  # fmt: skip
        persist.add_to_role_policy(
            iam.PolicyStatement(actions=["dynamodb:PutItem"], resources=[f"{table_arn}/CycleRuns"])
        )
        self.topic.grant_publish(persist)

        # ------------------------------------------------------------------ IoT Core
        self._iot(ingest)

        # ------------------------------------------------------------------ state machine
        self.state_machine = self._state_machine(weather, features, model, access, persist)

        # ------------------------------------------------------------------ scheduler
        sched_role = iam.Role(
            self,
            "SchedulerRole",
            assumed_by=iam.ServicePrincipal(
                "scheduler.amazonaws.com",
                conditions={"StringEquals": {"aws:SourceAccount": self.account}},
            ),
        )
        self.state_machine.grant_start_execution(sched_role)
        scheduler.CfnSchedule(
            self,
            "CycleSchedule",
            name=SCHEDULE_NAME,
            description="PredictCycle every 15 min. DISABLED by default: py tasks.py demo-on",
            schedule_expression="rate(15 minutes)",
            state="DISABLED",
            flexible_time_window=scheduler.CfnSchedule.FlexibleTimeWindowProperty(mode="OFF"),
            target=scheduler.CfnSchedule.TargetProperty(
                arn=self.state_machine.state_machine_arn,
                role_arn=sched_role.role_arn,
                input=json.dumps({"trigger": "schedule"}),
                retry_policy=scheduler.CfnSchedule.RetryPolicyProperty(
                    maximum_retry_attempts=0, maximum_event_age_in_seconds=300
                ),
            ),
        )

        self.simulate_fn = simulate
        for name, value in {
            "pipeline/state-machine-arn": self.state_machine.state_machine_arn,
            "pipeline/topic-arn": self.topic.topic_arn,
            "pipeline/schedule-name": SCHEDULE_NAME,
            "pipeline/simulate-function": simulate.function_name,
        }.items():
            ssm.StringParameter(
                self,
                f"Param-{name.replace('/', '-')}",
                parameter_name=f"{SSM_PREFIX}/{name}",
                string_value=value,
                tier=ssm.ParameterTier.STANDARD,
            )
        CfnOutput(self, "StateMachineArn", value=self.state_machine.state_machine_arn)
        CfnOutput(self, "AlertsTopicArn", value=self.topic.topic_arn)

    # ---------------------------------------------------------------------- helpers
    def function(
        self,
        name: str,
        timeout: int,
        memory: int = 256,
        environment: dict[str, str] | None = None,
    ) -> lambda_.Function:
        """arm64 Python 3.12 Lambda with its own role, a 7-day log group, the shared
        and Powertools layers, and no VPC."""
        log_group = logs.LogGroup(
            self,
            f"{name}-logs",
            log_group_name=f"/aws/lambda/civicshield-{name.replace('_', '-')}",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )
        return lambda_.Function(
            self,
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
            layers=[self.shared_layer, self.powertools],
            log_group=log_group,
            environment={
                "BUCKET": self.bucket,
                "POWERTOOLS_SERVICE_NAME": name,
                "POWERTOOLS_METRICS_NAMESPACE": "CivicShield",
                "POWERTOOLS_LOG_LEVEL": "INFO",
                **(environment or {}),
            },
        )

    def _read(self, fn: lambda_.Function, *keys: str) -> None:
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["s3:GetObject"], resources=[f"{self.bucket_arn}/{k}" for k in keys]
        ))  # fmt: skip

    def _write(self, fn: lambda_.Function, *keys: str) -> None:
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["s3:PutObject"], resources=[f"{self.bucket_arn}/{k}" for k in keys]
        ))  # fmt: skip

    def _iot(self, ingest: lambda_.Function) -> None:
        iot.CfnThing(self, "SimThing", thing_name=THING_NAME)
        arn = f"arn:aws:iot:{self.region}:{self.account}"
        policy = iot.CfnPolicy(
            self,
            "SimPolicy",
            policy_name="civicshield-sensor-sim",
            policy_document={
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": "iot:Connect",
                        "Resource": f"{arn}:client/{THING_NAME}",
                    },
                    {
                        # IAM resource syntax uses '*' where the MQTT filter uses '+'.
                        "Effect": "Allow",
                        "Action": "iot:Publish",
                        "Resource": f"{arn}:topic/civicshield/sensors/*",
                    },
                ],
            },
        )

        # The laptop simulator's X.509 certificate is optional. `py tasks.py sim-setup`
        # creates a private key + CSR locally (the key never leaves the machine), and
        # the certificate is issued from the CSR here, so it stays under IaC.
        if DEVICE_CSR.exists():
            cert = iot.CfnCertificate(
                self, "SimCertificate", status="ACTIVE",
                certificate_signing_request=DEVICE_CSR.read_text(encoding="utf-8"),
            )  # fmt: skip
            iot.CfnPolicyPrincipalAttachment(
                self, "SimPolicyAttach", policy_name=policy.ref, principal=cert.attr_arn
            )
            iot.CfnThingPrincipalAttachment(
                self, "SimThingAttach", thing_name=THING_NAME, principal=cert.attr_arn
            ).add_dependency(cert)
            CfnOutput(self, "SimCertificateId", value=cert.ref)

        rule_errors = logs.LogGroup(
            self,
            "IotRuleErrors",
            log_group_name="/aws/iot/civicshield-rule-errors",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )
        error_role = iam.Role(
            self, "IotErrorRole", assumed_by=iam.ServicePrincipal("iot.amazonaws.com")
        )
        rule_errors.grant_write(error_role)
        rule = iot.CfnTopicRule(
            self,
            "SensorRule",
            rule_name="civicshield_sensors",
            topic_rule_payload=iot.CfnTopicRule.TopicRulePayloadProperty(
                sql=f"SELECT *, topic(3) AS topic_ward, timestamp() AS received_ms "
                f"FROM '{TOPIC_FILTER}'",
                aws_iot_sql_version="2016-03-23",
                rule_disabled=False,
                actions=[
                    iot.CfnTopicRule.ActionProperty(
                        lambda_=iot.CfnTopicRule.LambdaActionProperty(
                            function_arn=ingest.function_arn
                        )
                    )
                ],
                error_action=iot.CfnTopicRule.ActionProperty(
                    cloudwatch_logs=iot.CfnTopicRule.CloudwatchLogsActionProperty(
                        log_group_name=rule_errors.log_group_name, role_arn=error_role.role_arn
                    )
                ),
            ),
        )
        ingest.add_permission(
            "AllowIotRule",
            principal=iam.ServicePrincipal("iot.amazonaws.com"),
            source_arn=rule.attr_arn,
            source_account=self.account,
        )

    def _state_machine(
        self,
        weather: lambda_.Function,
        features: lambda_.Function,
        model: lambda_.Function,
        access: lambda_.Function,
        persist: lambda_.Function,
    ) -> sfn.StateMachine:
        notify = tasks.SnsPublish(
            self,
            "NotifyFailure",
            topic=self.topic,
            subject="CivicShield: prediction cycle FAILED",
            message=sfn.TaskInput.from_object({
                "cycle_id": sfn.JsonPath.string_at("$.cycle_id"),
                "error": sfn.JsonPath.string_at("$.error.Error"),
                "cause": sfn.JsonPath.string_at("$.error.Cause"),
            }),  # fmt: skip
            result_path=sfn.JsonPath.DISCARD,
        )
        failed = notify.next(sfn.Fail(self, "CycleFailed", error="PredictCycleFailed"))

        def step(name: str, fn: lambda_.Function, key: str) -> tasks.LambdaInvoke:
            task = tasks.LambdaInvoke(
                self, name, lambda_function=fn, payload_response_only=True, result_path=f"$.{key}"
            )
            task.add_retry(
                errors=["States.ALL"],
                interval=Duration.seconds(2),
                backoff_rate=2.0,
                max_attempts=3,
            )
            task.add_catch(failed, result_path="$.error")
            return task

        init = sfn.Pass(
            self,
            "StartCycle",
            parameters={
                "cycle_id.$": "$$.Execution.StartTime",
                "input.$": "$",
            },
        )
        definition = (
            init.next(step("FetchWeather", weather, "weather"))
            .next(step("BuildFeatures", features, "features"))
            .next(step("InvokeModel", model, "model"))
            .next(step("Accessibility", access, "access"))
            .next(step("PersistAndAlert", persist, "result"))
            .next(sfn.Succeed(self, "CycleDone", output_path="$.result"))
        )
        log_group = logs.LogGroup(
            self,
            "StateMachineLogs",
            log_group_name=f"/aws/vendedlogs/states/{STATE_MACHINE_NAME}",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )
        return sfn.StateMachine(
            self,
            "PredictCycle",
            state_machine_name=STATE_MACHINE_NAME,
            state_machine_type=sfn.StateMachineType.EXPRESS,
            definition_body=sfn.DefinitionBody.from_chainable(definition),
            timeout=Duration.minutes(3),
            logs=sfn.LogOptions(
                destination=log_group, level=sfn.LogLevel.ALL, include_execution_data=True
            ),
            tracing_enabled=False,
        )
