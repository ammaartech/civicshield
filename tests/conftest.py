"""Shared fixtures: fake AWS (moto) seeded like the real data stack, and a loader
for the Lambda handlers (every one is called handler.py, so they are imported by path)."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import boto3
import pytest
from moto import mock_aws

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "data" / "static"
BUCKET = "civicshield-data-123456789012"

# Safe defaults for every test: fake credentials, the project region, Powertools quiet.
os.environ.update({
    "AWS_ACCESS_KEY_ID": "testing",
    "AWS_SECRET_ACCESS_KEY": "testing",
    "AWS_DEFAULT_REGION": "ap-south-1",
    "AWS_REGION": "ap-south-1",
    "POWERTOOLS_METRICS_NAMESPACE": "CivicShieldTest",
    "POWERTOOLS_SERVICE_NAME": "test",
    "POWERTOOLS_LOG_LEVEL": "WARNING",
})  # fmt: skip
os.environ.pop("AWS_PROFILE", None)


@dataclass
class FakeContext:
    function_name: str = "test"
    memory_limit_in_mb: int = 256
    invoked_function_arn: str = "arn:aws:lambda:ap-south-1:123456789012:function:test"
    aws_request_id: str = "req-1"


@pytest.fixture
def ctx() -> FakeContext:
    return FakeContext()


def load_handler(name: str) -> ModuleType:
    path = ROOT / "src" / "lambdas" / name / "handler.py"
    spec = importlib.util.spec_from_file_location(f"lambda_{name}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def static() -> dict[str, dict]:
    return {p.name: json.loads(p.read_text(encoding="utf-8")) for p in STATIC.glob("*.json")}


@pytest.fixture
def aws(static: dict[str, dict], monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, str]]:
    """moto account with the data bucket (static/ seeded), both tables and a topic."""
    import shared.aws

    with mock_aws():
        shared.aws.client.cache_clear()
        shared.aws.dynamodb.cache_clear()
        shared.aws._static_cache.clear()
        s3 = boto3.client("s3")
        s3.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"}
        )
        for name, doc in static.items():
            s3.put_object(Bucket=BUCKET, Key=f"static/{name}", Body=json.dumps(doc))
        ddb = boto3.client("dynamodb")
        for table, pk, sk in (("WardRisk", "ward_id", "ts"), ("CycleRuns", "pk", "cycle_id")):
            ddb.create_table(
                TableName=table,
                KeySchema=[{"AttributeName": pk, "KeyType": "HASH"},
                           {"AttributeName": sk, "KeyType": "RANGE"}],
                AttributeDefinitions=[{"AttributeName": pk, "AttributeType": "S"},
                                      {"AttributeName": sk, "AttributeType": "S"}],
                BillingMode="PAY_PER_REQUEST",
            )  # fmt: skip
        topic = boto3.client("sns").create_topic(Name="civicshield-alerts")["TopicArn"]
        env = {
            "BUCKET": BUCKET,
            "WARD_RISK_TABLE": "WardRisk",
            "CYCLE_RUNS_TABLE": "CycleRuns",
            "TOPIC_ARN": topic,
            "ENDPOINT_NAME": "civicshield-flood-xgb",
            "ALERTS_PARAM_PREFIX": "/civicshield/alerts",
            "MODEL_FUNCTION": "civicshield-invoke-model",
        }
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        yield env
        shared.aws.client.cache_clear()
        shared.aws.dynamodb.cache_clear()
        shared.aws._static_cache.clear()
