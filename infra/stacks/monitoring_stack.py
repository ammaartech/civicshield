"""Monitoring stack: one CloudWatch dashboard + two alarms (both inside the free tier:
3 dashboards and 10 alarm metrics are free).

Alarms (both email the existing civicshield-alerts topic):
  1. PredictCycle failed: any failed, timed-out or aborted execution (the state
     machine's own Catch already emails step failures; this also catches timeouts).
  2. Model fallback used: the SageMaker endpoint failed and the pure-Python model
     answered. The cycle still succeeded, but the endpoint needs attention.

Custom metrics come from Powertools EMF logs (namespace CivicShield, dimension
service=<function>), so they cost no PutMetricData calls.
"""

from __future__ import annotations

from typing import Any

from aws_cdk import Duration, Stack
from aws_cdk import aws_cloudwatch as cw
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_sns as sns
from constructs import Construct

from shared.constants import ENDPOINT_NAME

FUNCTIONS = (
    "fetch_weather",
    "build_features",
    "invoke_model",
    "accessibility",
    "persist_and_alert",
    "ingest_sensor",
    "simulate_scenario",
    "api",
)
FIVE_MIN = Duration.minutes(5)


def _custom(name: str, service: str, stat: str = "Sum") -> cw.Metric:
    return cw.Metric(
        namespace="CivicShield",
        metric_name=name,
        dimensions_map={"service": service},
        statistic=stat,
        period=FIVE_MIN,
    )


class MonitoringStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, *, api_id: str, **kwargs: Any):
        super().__init__(scope, construct_id, **kwargs)
        region, account = self.region, self.account
        sm_arn = f"arn:aws:states:{region}:{account}:stateMachine:civicshield-predict-cycle"
        topic = sns.Topic.from_topic_arn(
            self, "Alerts", f"arn:aws:sns:{region}:{account}:civicshield-alerts"
        )

        def states(name: str) -> cw.Metric:
            return cw.Metric(
                namespace="AWS/States",
                metric_name=name,
                statistic="Sum",
                dimensions_map={"StateMachineArn": sm_arn},
                period=FIVE_MIN,
            )

        failed = cw.MathExpression(
            expression="failed + timedout + aborted",
            using_metrics={
                "failed": states("ExecutionsFailed"),
                "timedout": states("ExecutionsTimedOut"),
                "aborted": states("ExecutionsAborted"),
            },
            label="Failed cycles",
            period=FIVE_MIN,
        )
        fallback = _custom("ModelFallbackUsed", "invoke_model")

        for alarm_id, metric, desc in (
            ("CycleFailedAlarm", failed, "PredictCycle failed, timed out or was aborted"),
            (
                "ModelFallbackAlarm",
                fallback,
                "SageMaker endpoint failed; the local fallback model answered",
            ),
        ):
            alarm = cw.Alarm(
                self,
                alarm_id,
                alarm_name=f"civicshield-{alarm_id.removesuffix('Alarm').lower()}",
                alarm_description=desc,
                metric=metric,
                threshold=1,
                evaluation_periods=1,
                comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
                treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
            )
            alarm.add_alarm_action(cw_actions.SnsAction(topic))

        def sagemaker(name: str, stat: str) -> cw.Metric:
            return cw.Metric(
                namespace="AWS/SageMaker",
                metric_name=name,
                statistic=stat,
                dimensions_map={"EndpointName": ENDPOINT_NAME, "VariantName": "AllTraffic"},
                period=FIVE_MIN,
            )

        def api(name: str) -> cw.Metric:
            return cw.Metric(
                namespace="AWS/ApiGateway",
                metric_name=name,
                statistic="Sum",
                dimensions_map={"ApiId": api_id},
                period=FIVE_MIN,
            )

        def fn_metric(name: str, fn: str, stat: str = "Sum") -> cw.Metric:
            return cw.Metric(
                namespace="AWS/Lambda",
                metric_name=name,
                statistic=stat,
                label=fn,
                dimensions_map={"FunctionName": f"civicshield-{fn.replace('_', '-')}"},
                period=FIVE_MIN,
            )

        board = cw.Dashboard(self, "Dashboard", dashboard_name="CivicShield")
        board.add_widgets(
            cw.TextWidget(
                markdown="# CivicShield operations\nPrediction cycles, model health, flood "
                "impact, ingest and API. Alarms email *civicshield-alerts*.",
                width=24,
                height=2,
            )
        )
        board.add_widgets(
            cw.GraphWidget(
                title="Prediction cycles", width=8, left=[states("ExecutionsSucceeded"), failed]
            ),
            cw.GraphWidget(
                title="Model call latency (ms) + cold starts",
                width=8,
                left=[_custom("ModelLatencyMs", "invoke_model", "Maximum")],
                right=[_custom("ModelColdStarts", "invoke_model"), fallback],
            ),
            cw.GraphWidget(
                title="SageMaker serverless endpoint",
                width=8,
                left=[sagemaker("Invocations", "Sum"), sagemaker("ModelSetupTime", "Maximum")],
                right=[sagemaker("ModelLatency", "Average")],
            ),
        )
        board.add_widgets(
            cw.GraphWidget(
                title="Flood impact per cycle",
                width=8,
                left=[
                    _custom("HighRiskWards", "persist_and_alert", "Maximum"),
                    _custom("WardsCutOff", "accessibility", "Maximum"),
                    _custom("HospitalsOffline", "accessibility", "Maximum"),
                ],
                right=[_custom("AlertsSent", "persist_and_alert")],
            ),
            cw.GraphWidget(
                title="IoT sensor ingest",
                width=8,
                left=[
                    _custom("SensorReadingsStored", "ingest_sensor"),
                    _custom("SensorReadingsRejected", "ingest_sensor"),
                    _custom("FreshSensorWards", "build_features", "Maximum"),
                ],
            ),
            cw.GraphWidget(
                title="HTTP API", width=8, left=[api("Count")], right=[api("4xx"), api("5xx")]
            ),
        )
        board.add_widgets(
            cw.GraphWidget(
                title="Lambda errors", width=12, left=[fn_metric("Errors", f) for f in FUNCTIONS]
            ),
            cw.GraphWidget(
                title="Lambda duration p-max (ms)",
                width=12,
                left=[fn_metric("Duration", f, "Maximum") for f in FUNCTIONS],
            ),
        )
