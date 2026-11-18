"""CivicShield HTTP API: one Lambda, routes inside (API Gateway HTTP API, payload v2).

Served to browsers through CloudFront under /api/* (same origin as the dashboard,
so no CORS is configured at all).

  GET  /api/wards              latest state of all 30 wards (one BatchGetItem)
  GET  /api/wards/{id}         latest + last 24 h history for one ward
  GET  /api/hospitals          hospitals + offline flag from the latest cycle
  GET  /api/cycles/latest      summary of the most recent cycle
  GET  /api/alerts             recent notifiable state changes (alert feed)
  POST /api/subscribe          {"email": ...} -> SNS email subscription
  POST /api/cycle/run          run one cycle now          (needs x-demo-key)
  POST /api/simulate           {"scenario", "wards"?}     (needs x-demo-key)

The demo key lives in SSM Parameter Store as a SecureString (`py tasks.py
api-key`); the dashboard asks the presenter for it, it is never in the JS bundle.
"""

from __future__ import annotations

import hmac
import json
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.event_handler import APIGatewayHttpResolver
from aws_lambda_powertools.event_handler.exceptions import (
    BadRequestError,
    NotFoundError,
    ServiceError,
    UnauthorizedError,
)
from aws_lambda_powertools.metrics import MetricUnit
from boto3.dynamodb.conditions import Key
from botocore.config import Config

from shared.aws import client, dynamodb, env, from_ddb, static_doc, table
from shared.constants import CYCLE_PK, LATEST_PREFIX, LATEST_SK
from shared.physics import SCENARIOS

logger = Logger()
metrics = Metrics()
app = APIGatewayHttpResolver(strip_prefixes=["/api"])

EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,185}\.[A-Za-z]{2,24}$")
WARD_ID = re.compile(r"^[A-Z_]{2,32}$")
KEY_TTL_S = 300
SYNC_CONFIG = Config(read_timeout=26, connect_timeout=3, retries={"max_attempts": 1})
_key_cache: tuple[float, str] | None = None


# ---------------------------------------------------------------- helpers
def _wards() -> list[dict[str, Any]]:
    return static_doc(env("BUCKET"), "wards.json")["wards"]


def _latest_cycles(limit: int) -> list[dict[str, Any]]:
    out = table(env("CYCLE_RUNS_TABLE")).query(
        KeyConditionExpression=Key("pk").eq(CYCLE_PK), ScanIndexForward=False, Limit=limit
    )
    return [from_ddb(i) for i in out.get("Items", [])]


def _json_body() -> dict[str, Any]:
    raw = app.current_event.decoded_body or ""  # API Gateway base64-encodes non-JSON types
    if len(raw) > 2048:
        raise BadRequestError("body too large")
    try:
        body = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise BadRequestError("body must be JSON") from exc
    if not isinstance(body, dict):
        raise BadRequestError("body must be a JSON object")
    return body


def _demo_key() -> str:
    global _key_cache
    if _key_cache and time.monotonic() - _key_cache[0] < KEY_TTL_S:
        return _key_cache[1]
    try:
        value = client("ssm").get_parameter(Name=env("DEMO_KEY_PARAM"), WithDecryption=True)
    except client("ssm").exceptions.ParameterNotFound as exc:
        raise ServiceError(503, "demo key not configured (py tasks.py api-key)") from exc
    _key_cache = (time.monotonic(), value["Parameter"]["Value"])
    return _key_cache[1]


def _require_demo_key() -> None:
    given = app.current_event.headers.get("x-demo-key", "")
    if not given or not hmac.compare_digest(given.encode(), _demo_key().encode()):
        metrics.add_metric(name="ApiUnauthorized", unit=MetricUnit.Count, value=1)
        raise UnauthorizedError("missing or wrong x-demo-key")


# ---------------------------------------------------------------- read routes
@app.get("/wards")
def list_wards() -> dict[str, Any]:
    wards = _wards()
    keys = [{"ward_id": f"{LATEST_PREFIX}{w['ward_id']}", "ts": LATEST_SK} for w in wards]
    name = env("WARD_RISK_TABLE")
    resp = dynamodb().batch_get_item(RequestItems={name: {"Keys": keys}})
    latest = {
        i["ward_id"].removeprefix(LATEST_PREFIX): from_ddb(i)
        for i in resp["Responses"].get(name, [])
    }
    out = []
    for w in wards:
        state = latest.get(w["ward_id"], {})
        state.pop("ward_id", None)
        state.pop("ts", None)
        out.append({**{k: w[k] for k in ("ward_id", "name", "lat", "lon")}, **state})
    return {"wards": out, "count": len(out)}


@app.get("/wards/<ward_id>")
def get_ward(ward_id: str) -> dict[str, Any]:
    ward_id = ward_id.upper()
    meta = next((w for w in _wards() if w["ward_id"] == ward_id), None)
    if not WARD_ID.match(ward_id) or meta is None:
        raise NotFoundError(f"unknown ward {ward_id}")
    t = table(env("WARD_RISK_TABLE"))
    latest = t.get_item(Key={"ward_id": f"{LATEST_PREFIX}{ward_id}", "ts": LATEST_SK}).get("Item")
    since = (datetime.now(UTC) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    hist = t.query(KeyConditionExpression=Key("ward_id").eq(ward_id) & Key("ts").gte(since))
    history = [
        {k: v for k, v in from_ddb(i).items() if k in
         ("ts", "flood_prob", "level", "access", "eta_flood_min", "rain_3h_mm")}
        for i in hist.get("Items", [])
    ]  # fmt: skip
    return {"ward": {**meta, **(from_ddb(latest) if latest else {})}, "history": history}


@app.get("/hospitals")
def list_hospitals() -> dict[str, Any]:
    hospitals = static_doc(env("BUCKET"), "hospitals.json")["hospitals"]
    cycles = _latest_cycles(1)
    offline = set(cycles[0].get("hospitals_offline", [])) if cycles else set()
    return {"hospitals": [{**h, "offline": h["hospital_id"] in offline} for h in hospitals]}


@app.get("/cycles/latest")
def latest_cycle() -> dict[str, Any]:
    cycles = _latest_cycles(1)
    if not cycles:
        raise NotFoundError("no cycle has run yet")
    cycle = cycles[0]
    cycle.pop("pk", None)
    cycle.pop("ttl", None)
    return {"cycle": cycle}


@app.get("/alerts")
def recent_alerts() -> dict[str, Any]:
    names = {w["ward_id"]: w["name"] for w in _wards()}
    feed = []
    for cycle in _latest_cycles(12):
        for c in cycle.get("changes", []):
            feed.append({**c, "cycle_id": cycle["cycle_id"], "name": names.get(c["ward_id"])})
    return {"alerts": feed[:40]}


# ---------------------------------------------------------------- write routes
@app.post("/subscribe")
def subscribe() -> dict[str, Any]:
    email = str(_json_body().get("email", "")).strip()
    if len(email) > 254 or not EMAIL.match(email):
        raise BadRequestError("a valid email address is required")
    client("sns").subscribe(TopicArn=env("TOPIC_ARN"), Protocol="email", Endpoint=email)
    metrics.add_metric(name="Subscriptions", unit=MetricUnit.Count, value=1)
    return {"status": "pending_confirmation", "message": "Check your inbox to confirm."}


@app.post("/cycle/run")
def run_cycle() -> dict[str, Any]:
    _require_demo_key()
    sfn = client("stepfunctions", config=SYNC_CONFIG)
    try:
        out = sfn.start_sync_execution(
            stateMachineArn=env("STATE_MACHINE_ARN"), input=json.dumps({"trigger": "dashboard"})
        )
    except Exception as exc:  # read timeout: the cycle keeps running server-side
        logger.warning("cycle still running after API timeout", extra={"error": str(exc)})
        return {"status": "RUNNING", "message": "Cycle started; the map refreshes when it ends."}
    if out["status"] != "SUCCEEDED":
        raise ServiceError(502, f"cycle {out['status']}: {out.get('error', '')}")
    return {"status": "SUCCEEDED", "summary": json.loads(out["output"])}


@app.post("/simulate")
def simulate() -> dict[str, Any]:
    _require_demo_key()
    body = _json_body()
    scenario = str(body.get("scenario", "")).lower()
    if scenario not in SCENARIOS:
        raise BadRequestError(f"scenario must be one of {sorted(SCENARIOS)}")
    payload: dict[str, Any] = {"scenario": scenario}
    if body.get("wards") is not None:
        known = {w["ward_id"] for w in _wards()}
        wards = body["wards"]
        if not isinstance(wards, list) or not wards or not {str(w) for w in wards} <= known:
            raise BadRequestError("wards must be a non-empty list of known ward ids")
        payload["wards"] = [str(w) for w in wards]
    out = client("lambda").invoke(
        FunctionName=env("SIMULATE_FUNCTION"), Payload=json.dumps(payload).encode()
    )
    result = json.loads(out["Payload"].read())
    if out.get("FunctionError"):
        raise ServiceError(502, "simulator failed")
    return result


@metrics.log_metrics
@logger.inject_lambda_context
def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return app.resolve(event, context)
