"""Small AWS helpers shared by the Lambdas (clients are created once per container)."""

from __future__ import annotations

import json
import os
from decimal import Decimal
from functools import cache
from typing import Any

import boto3
from botocore.config import Config

from .constants import S3_STATIC

# max_pool_connections: build_features reads 30 sensor files on 30 threads; boto3's
# default pool of 10 connections would make two thirds of them wait.
RETRY_CONFIG = Config(
    retries={"max_attempts": 3, "mode": "standard"}, connect_timeout=3, max_pool_connections=32
)


@cache
def client(service: str, **kwargs: Any) -> Any:
    return boto3.client(service, config=kwargs.pop("config", RETRY_CONFIG), **kwargs)


@cache
def dynamodb() -> Any:
    """DynamoDB service resource (accepts/returns plain Python types)."""
    return boto3.resource("dynamodb", config=RETRY_CONFIG)


def table(name: str) -> Any:
    return dynamodb().Table(name)


def env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"missing environment variable {name}")
    return value


def get_json(bucket: str, key: str) -> Any:
    body = client("s3").get_object(Bucket=bucket, Key=key)["Body"].read()
    return json.loads(body)


def put_json(bucket: str, key: str, doc: Any) -> None:
    client("s3").put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(doc, separators=(",", ":")).encode(),
        ContentType="application/json",
    )


_static_cache: dict[str, Any] = {}


def static_doc(bucket: str, name: str) -> Any:
    """static/<name> from S3, cached for the life of the container."""
    if name not in _static_cache:
        _static_cache[name] = get_json(bucket, f"{S3_STATIC}{name}")
    return _static_cache[name]


def to_ddb(value: Any) -> Any:
    """Floats -> Decimal (DynamoDB rejects float), recursively; None values dropped."""
    if isinstance(value, float):
        return Decimal(str(round(value, 4)))
    if isinstance(value, dict):
        return {k: to_ddb(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [to_ddb(v) for v in value]
    return value


def from_ddb(value: Any) -> Any:
    """Decimal -> int/float, recursively (for JSON responses)."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: from_ddb(v) for k, v in value.items()}
    if isinstance(value, list):
        return [from_ddb(v) for v in value]
    return value
