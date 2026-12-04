"""CivicShield HTTP API: one Lambda, routes inside (API Gateway HTTP API, payload v2).

Served to browsers through CloudFront under /api/* (same origin as the dashboard,
so no CORS is configured at all).

  GET  /api/wards              latest state of all 30 wards (one BatchGetItem)
  GET  /api/wards/{id}         latest + last 24 h history for one ward
  GET  /api/hospitals          hospitals + offline flag from the latest cycle
  GET  /api/cycles/latest      summary of the most recent cycle
  GET  /api/alerts             recent notifiable state changes (alert feed)
  POST /api/route              {"lat", "lon"} -> nearest working hospital + route
                               (road geometry from AWS Location only with x-demo-key)
  POST /api/subscribe          {"email": ...} -> SES verification email
  POST /api/warm               wake the model endpoint      (needs x-demo-key)
  POST /api/cycle/run          run one cycle now            (needs x-demo-key)
  POST /api/simulate           {"scenario", "wards"?, "run_cycle"?}  (needs x-demo-key)
                               run_cycle: wait for the readings to land, then run
                               a cycle, so one click shows the result

The demo key lives in SSM Parameter Store as a SecureString (`py tasks.py
api-key`); the dashboard asks the presenter for it, it is never in the JS bundle.
"""

from __future__ import annotations

import hmac
import json
import math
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
from shared.constants import CYCLE_PK, LATEST_PREFIX, LATEST_SK, S3_SENSOR_LATEST
from shared.navigate import OutsideCity, RoadRoute, plan
from shared.physics import SCENARIOS

logger = Logger()
metrics = Metrics()
app = APIGatewayHttpResolver(strip_prefixes=["/api"])

EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,185}\.[A-Za-z]{2,24}$")
WARD_ID = re.compile(r"^[A-Z_]{2,32}$")
KEY_TTL_S = 300
# The API has 29 s in all; leave room for simulate + waiting for the readings.
SYNC_CONFIG = Config(read_timeout=21, connect_timeout=3, retries={"max_attempts": 1})
INGEST_WAIT_S = 6.0  # readings normally land in S3 within 1-2 s of publishing
MAX_SUBSCRIBERS = 50  # SES identities this API will create (abuse cap)
CITY_BOUNDS = (12.7, 13.3, 77.3, 77.9)  # lat min/max, lon min/max (generous)
_key_cache: tuple[float, str] | None = None


# ---------------------------------------------------------------- helpers
def _wards() -> list[dict[str, Any]]:
    return static_doc(env("BUCKET"), "wards.json")["wards"]


def _latest_cycles(limit: int) -> list[dict[str, Any]]:
    out = table(env("CYCLE_RUNS_TABLE")).query(
        KeyConditionExpression=Key("pk").eq(CYCLE_PK), ScanIndexForward=False, Limit=limit
    )
    return [from_ddb(i) for i in out.get("Items", [])]


def _latest_states(ward_ids: list[str]) -> dict[str, dict[str, Any]]:
    keys = [{"ward_id": f"{LATEST_PREFIX}{w}", "ts": LATEST_SK} for w in ward_ids]
    name = env("WARD_RISK_TABLE")
    resp = dynamodb().batch_get_item(RequestItems={name: {"Keys": keys}})
    return {
        i["ward_id"].removeprefix(LATEST_PREFIX): from_ddb(i)
        for i in resp["Responses"].get(name, [])
    }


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


def _require_demo_key(optional: bool = False) -> bool:
    """True when a correct x-demo-key was sent. A wrong key is always refused;
    a missing one is refused unless `optional`."""
    given = app.current_event.headers.get("x-demo-key", "")
    if not given and optional:
        return False
    if not given or not hmac.compare_digest(given.encode(), _demo_key().encode()):
        metrics.add_metric(name="ApiUnauthorized", unit=MetricUnit.Count, value=1)
        raise UnauthorizedError("missing or wrong x-demo-key")
    return True


def _warm_model() -> None:
    """Fire-and-forget: wake the serverless endpoint before a cycle needs it."""
    try:
        client("lambda").invoke(FunctionName=env("MODEL_FUNCTION"), InvocationType="Event",
                                Payload=b'{"warm": true}')  # fmt: skip
    except Exception:  # noqa: BLE001 - warming is an optimisation, never an error
        logger.warning("model warm-up could not be started", exc_info=True)


def _road(origin: tuple[float, float], dest: tuple[float, float],
          avoid: list[list[list[float]]]) -> RoadRoute | None:  # fmt: skip
    """Driving route from AWS Location Service (geo-routes), avoiding flooded wards."""
    kwargs: dict[str, Any] = {
        "Origin": [origin[1], origin[0]],
        "Destination": [dest[1], dest[0]],
        "TravelMode": "Car",
        "DepartNow": True,
        "LegGeometryFormat": "Simple",
    }
    if avoid:
        kwargs["Avoid"] = {"Areas": [{"Geometry": {"Polygon": [ring]}} for ring in avoid]}
    try:
        out = client("geo-routes").calculate_routes(**kwargs)
    except Exception:
        logger.warning("road routing failed; using the ward-graph route", exc_info=True)
        metrics.add_metric(name="RoadRouteFailed", unit=MetricUnit.Count, value=1)
        return None
    if not out.get("Routes"):
        return None
    route = out["Routes"][0]
    coords = [(lat, lon) for leg in route["Legs"] for lon, lat in leg["Geometry"]["LineString"]]
    metrics.add_metric(name="RoadRoutes", unit=MetricUnit.Count, value=1)
    return RoadRoute(coords, float(route["Summary"]["Duration"]),
                     float(route["Summary"]["Distance"]))  # fmt: skip


# ---------------------------------------------------------------- read routes
@app.get("/wards")
def list_wards() -> dict[str, Any]:
    wards = _wards()
    latest = _latest_states([w["ward_id"] for w in wards])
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


@app.post("/route")
def route() -> dict[str, Any]:
    """Nearest hospital that still works, from an exact point (a dropped pin).
    Public; the road geometry (a paid AWS Location call) needs the demo key."""
    body = _json_body()
    try:
        lat, lon = float(body["lat"]), float(body["lon"])
    except (KeyError, TypeError, ValueError) as exc:
        raise BadRequestError("lat and lon must be numbers") from exc
    lat_lo, lat_hi, lon_lo, lon_hi = CITY_BOUNDS
    if not (math.isfinite(lat) and math.isfinite(lon)
            and lat_lo <= lat <= lat_hi and lon_lo <= lon <= lon_hi):  # fmt: skip
        raise BadRequestError("that point is outside Bengaluru")
    use_road = _require_demo_key(optional=True)
    bucket = env("BUCKET")
    wards = _wards()
    probs = {w: float(s["flood_prob"]) for w, s in _latest_states([w["ward_id"] for w in wards])
             .items() if "flood_prob" in s}  # fmt: skip
    try:
        result = plan(
            lat, lon,
            wards=wards,
            cells=static_doc(bucket, "cells.json"),
            edges=static_doc(bucket, "graph.json")["edges"],
            hospitals=static_doc(bucket, "hospitals.json")["hospitals"],
            probs=probs,
            road=_road if use_road else None,
        )  # fmt: skip
    except OutsideCity as exc:
        raise BadRequestError(str(exc)) from exc
    cycles = _latest_cycles(1)
    result["cycle_id"] = cycles[0]["cycle_id"] if cycles else None
    result["road_routing"] = use_road
    return result


# ---------------------------------------------------------------- write routes
@app.post("/subscribe")
def subscribe() -> dict[str, Any]:
    """SES sends the address a one-time verification link. In the SES sandbox an
    address can only receive alerts once verified, so verified = subscribed."""
    email = str(_json_body().get("email", "")).strip()
    if len(email) > 254 or not EMAIL.match(email):
        raise BadRequestError("a valid email address is required")
    ses = client("sesv2")
    existing = ses.list_email_identities(PageSize=100).get("EmailIdentities", [])
    if any(i["IdentityName"].lower() == email.lower() for i in existing):
        return {"status": "already_subscribed",
                "message": "Already subscribed (or awaiting the verification click)."}  # fmt: skip
    if len(existing) >= MAX_SUBSCRIBERS:
        raise ServiceError(429, "subscriber limit reached for this demo")
    ses.create_email_identity(EmailIdentity=email, Tags=[
        {"Key": "project", "Value": "civicshield"}, {"Key": "env", "Value": "demo"},
        {"Key": "owner", "Value": "faisal"}])  # fmt: skip
    metrics.add_metric(name="Subscriptions", unit=MetricUnit.Count, value=1)
    return {"status": "pending_confirmation",
            "message": "Check your inbox: click the link from Amazon Web Services to start "
                       "getting alerts."}  # fmt: skip


@app.post("/warm")
def warm() -> dict[str, Any]:
    _require_demo_key()
    _warm_model()
    return {"status": "warming"}


def _start_cycle(trigger: str) -> dict[str, Any]:
    sfn = client("stepfunctions", config=SYNC_CONFIG)
    try:
        out = sfn.start_sync_execution(
            stateMachineArn=env("STATE_MACHINE_ARN"), input=json.dumps({"trigger": trigger})
        )
    except Exception as exc:  # read timeout: the cycle keeps running server-side
        logger.warning("cycle still running after API timeout", extra={"error": str(exc)})
        return {"status": "RUNNING", "message": "Cycle started; the map refreshes when it ends."}
    if out["status"] != "SUCCEEDED":
        raise ServiceError(502, f"cycle {out['status']}: {out.get('error', '')}")
    return {"status": "SUCCEEDED", "summary": json.loads(out["output"])}


@app.post("/cycle/run")
def run_cycle() -> dict[str, Any]:
    _require_demo_key()
    return _start_cycle("dashboard")


def _wait_for_readings(since_iso: str, expected: int) -> int:
    """Poll S3 until `expected` latest-reading files are newer than `since_iso`
    (the IoT rule -> ingest Lambda path is asynchronous). Returns how many landed."""
    since = datetime.fromisoformat(since_iso) - timedelta(seconds=1)  # S3 times are whole seconds
    deadline = time.monotonic() + INGEST_WAIT_S
    fresh = 0
    while True:
        listed = client("s3").list_objects_v2(Bucket=env("BUCKET"), Prefix=S3_SENSOR_LATEST)
        fresh = sum(o["LastModified"] >= since for o in listed.get("Contents", []))
        if fresh >= expected or time.monotonic() > deadline:
            return fresh
        time.sleep(0.3)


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
    run = bool(body.get("run_cycle"))
    if run:
        _warm_model()  # overlaps the model's cold start with publishing + ingest
    out = client("lambda").invoke(
        FunctionName=env("SIMULATE_FUNCTION"), Payload=json.dumps(payload).encode()
    )
    result = json.loads(out["Payload"].read())
    if out.get("FunctionError"):
        raise ServiceError(502, "simulator failed")
    if run:
        landed = _wait_for_readings(result["published_at"], result["published"])
        result["readings_landed"] = landed
        result["cycle"] = _start_cycle("simulate")
    return result


@metrics.log_metrics
@logger.inject_lambda_context
def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return app.resolve(event, context)
