"""API Lambda: every route, input validation and the demo-key guard (moto)."""

from __future__ import annotations

import json
from typing import Any

import boto3
import pytest
from conftest import BUCKET, load_handler

pytestmark = pytest.mark.usefixtures("aws")
KEY_PARAM = "/civicshield/api/demo-key"


def _event(method: str, path: str, body: Any = None, headers: dict | None = None) -> dict:
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"content-type": "application/json", **(headers or {})},
        "requestContext": {
            "http": {"method": method, "path": path, "protocol": "HTTP/1.1",
                     "sourceIp": "1.2.3.4", "userAgent": "pytest"},
            "requestId": "r1", "routeKey": "$default", "stage": "$default",
        },  # fmt: skip
        "body": body if isinstance(body, str) or body is None else json.dumps(body),
        "isBase64Encoded": False,
    }


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DEMO_KEY_PARAM", KEY_PARAM)
    monkeypatch.setenv("STATE_MACHINE_ARN", "arn:aws:states:ap-south-1:123456789012:stateMachine:x")
    monkeypatch.setenv("SIMULATE_FUNCTION", "civicshield-simulate-scenario")
    mod = load_handler("api")
    mod._key_cache = None
    return mod


def call(api, ctx, *args, **kwargs) -> tuple[int, dict]:
    out = api.handler(_event(*args, **kwargs), ctx)
    return out["statusCode"], json.loads(out["body"])


def _seed_cycle(ctx, monkeypatch) -> None:
    """Run one cloudburst cycle through the real pipeline handlers."""
    from test_handlers import _cycle

    ingest, sim = load_handler("ingest_sensor"), load_handler("simulate_scenario")
    wards = json.loads(open("data/static/wards.json").read())["wards"]
    for r in sim.readings(wards, "cloudburst", None, seed=1):
        ingest.handler(r, ctx)
    _cycle(ctx, monkeypatch, "2099-01-01T00:00:00Z", {"source": "test", "wards": {}})


def test_read_routes_before_any_cycle(api, ctx) -> None:
    status, body = call(api, ctx, "GET", "/api/wards")
    assert status == 200 and body["count"] == 30 and "level" not in body["wards"][0]
    assert call(api, ctx, "GET", "/api/cycles/latest")[0] == 404
    status, body = call(api, ctx, "GET", "/api/hospitals")
    assert status == 200 and not any(h["offline"] for h in body["hospitals"])


def test_read_routes_after_cloudburst(api, ctx, monkeypatch) -> None:
    _seed_cycle(ctx, monkeypatch)
    _, body = call(api, ctx, "GET", "/api/wards")
    bellandur = next(w for w in body["wards"] if w["ward_id"] == "BELLANDUR")
    assert bellandur["level"] == "SEVERE" and bellandur["name"] == "Bellandur"
    assert isinstance(bellandur["flood_prob"], float)

    status, body = call(api, ctx, "GET", "/api/wards/bellandur")
    assert status == 200 and body["ward"]["access"] == "CUT_OFF"

    _, body = call(api, ctx, "GET", "/api/hospitals")
    offline = {h["hospital_id"] for h in body["hospitals"] if h["offline"]}
    assert {"H-BELLANDUR", "H-KORAMANGALA"} <= offline

    _, body = call(api, ctx, "GET", "/api/cycles/latest")
    assert body["cycle"]["wards_by_level"]["SEVERE"] == 8 and "pk" not in body["cycle"]

    _, body = call(api, ctx, "GET", "/api/alerts")
    assert body["alerts"] and body["alerts"][0]["direction"] == "worse"
    assert all(a["name"] for a in body["alerts"])


@pytest.mark.parametrize("path", ["/api/wards/ATLANTIS", "/api/wards/../../etc", "/api/nope"])
def test_unknown_paths_404(api, ctx, path: str) -> None:
    assert call(api, ctx, "GET", path)[0] == 404


@pytest.mark.parametrize(
    "body", [{"email": "not-an-email"}, {"email": "a@b"}, {}, "not json", [1], {"email": "x" * 300}]
)
def test_subscribe_validates(api, ctx, body: Any) -> None:
    assert call(api, ctx, "POST", "/api/subscribe", body)[0] == 400


def test_base64_body_is_decoded(api, ctx) -> None:
    import base64

    event = _event("POST", "/api/subscribe")
    event["body"] = base64.b64encode(b'{"email": "b64@example.com"}').decode()
    event["isBase64Encoded"] = True
    assert api.handler(event, ctx)["statusCode"] == 200


def test_subscribe_starts_ses_verification(api, ctx) -> None:
    status, body = call(api, ctx, "POST", "/api/subscribe", {"email": "student@example.com"})
    assert status == 200 and body["status"] == "pending_confirmation"
    ids = boto3.client("sesv2").list_email_identities()["EmailIdentities"]
    assert [i["IdentityName"] for i in ids] == ["student@example.com"]
    status, body = call(api, ctx, "POST", "/api/subscribe", {"email": "Student@example.com"})
    assert status == 200 and body["status"] == "already_subscribed"


def test_subscribe_is_capped(api, ctx, monkeypatch) -> None:
    monkeypatch.setattr(api, "MAX_SUBSCRIBERS", 1)
    assert call(api, ctx, "POST", "/api/subscribe", {"email": "one@example.com"})[0] == 200
    assert call(api, ctx, "POST", "/api/subscribe", {"email": "two@example.com"})[0] == 429


def test_route_without_key_uses_ward_graph(api, ctx, monkeypatch) -> None:
    _seed_cycle(ctx, monkeypatch)
    # Inside the cloudburst cell: flooded, so no ambulance route.
    status, body = call(api, ctx, "POST", "/api/route", {"lat": 12.9352, "lon": 77.6245})
    assert status == 200 and body["status"] == "CUT_OFF" and body["road_routing"] is False
    assert body["origin"]["ward_id"] == "KORAMANGALA" and body["cycle_id"]
    assert "H-KORAMANGALA" in body["hospitals_offline"]
    # Next door in Jayanagar: an open hospital, reached without entering flooded wards.
    status, body = call(api, ctx, "POST", "/api/route", {"lat": 12.9271, "lon": 77.5850})
    assert status == 200 and body["status"] == "OK" and body["route"]["source"] == "ward-graph"
    assert body["route"]["hospital_id"] not in body["hospitals_offline"]
    assert not set(body["route"]["wards"]) & set(body["avoided_wards"])


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"lat": "x", "lon": 1},
        {"lat": 28.6, "lon": 77.2},
        {"lat": float("nan"), "lon": 77.6},
        {"lat": 12.71, "lon": 77.31},
    ],
)
def test_route_validates(api, ctx, body: Any) -> None:
    assert call(api, ctx, "POST", "/api/route", body)[0] == 400


def test_route_with_key_asks_aws_location(api, ctx, monkeypatch) -> None:
    boto3.client("ssm").put_parameter(Name=KEY_PARAM, Value="s3cret", Type="SecureString")
    asked: list[dict] = []

    class FakeGeo:
        def calculate_routes(self, **kw: Any) -> dict:
            asked.append(kw)
            (lon0, lat0), (lon1, lat1) = kw["Origin"], kw["Destination"]
            return {
                "Routes": [
                    {
                        "Summary": {"Duration": 600, "Distance": 4200},
                        "Legs": [{"Geometry": {"LineString": [[lon0, lat0], [lon1, lat1]]}}],
                    }
                ]
            }

    real = api.client
    monkeypatch.setattr(
        api, "client", lambda svc, **kw: FakeGeo() if svc == "geo-routes" else real(svc, **kw)
    )
    status, body = call(api, ctx, "POST", "/api/route", {"lat": 12.9352, "lon": 77.6245},
                        headers={"x-demo-key": "s3cret"})  # fmt: skip
    assert status == 200 and body["road_routing"] and body["route"]["source"] == "aws-location"
    assert asked[0]["Origin"] == [77.6245, 12.9352] and asked[0]["TravelMode"] == "Car"
    assert call(api, ctx, "POST", "/api/route", {"lat": 12.9352, "lon": 77.6245},
                headers={"x-demo-key": "nope"})[0] == 401  # fmt: skip


def test_protected_routes_need_the_demo_key(api, ctx) -> None:
    assert call(api, ctx, "POST", "/api/cycle/run")[0] == 401  # no header
    # key not configured yet -> 503, never open by default
    assert call(api, ctx, "POST", "/api/cycle/run", headers={"x-demo-key": "guess"})[0] == 503
    boto3.client("ssm").put_parameter(Name=KEY_PARAM, Value="s3cret", Type="SecureString")
    api._key_cache = None
    assert call(api, ctx, "POST", "/api/cycle/run")[0] == 401
    assert call(api, ctx, "POST", "/api/simulate", {"scenario": "clear"},
                headers={"x-demo-key": "wrong"})[0] == 401  # fmt: skip


def test_run_cycle_and_simulate_with_key(api, ctx, monkeypatch) -> None:
    boto3.client("ssm").put_parameter(Name=KEY_PARAM, Value="s3cret", Type="SecureString")
    key = {"x-demo-key": "s3cret"}

    class FakeSfn:
        def start_sync_execution(self, **kw: Any) -> dict:
            assert json.loads(kw["input"])["trigger"] in ("dashboard", "simulate")
            return {"status": "SUCCEEDED", "output": json.dumps({"high_risk_wards": 8})}

    warmed: list[str] = []

    class FakeLambda:
        def invoke(
            self, FunctionName: str, Payload: bytes, InvocationType: str = ""
        ) -> dict:  # noqa: N803
            import io

            if InvocationType == "Event":
                warmed.append(FunctionName)
                return {}

            out = {"published": 30, "published_at": "2000-01-01T00:00:00+00:00",
                   **json.loads(Payload)}  # fmt: skip
            return {"Payload": io.BytesIO(json.dumps(out).encode())}

    real_client = api.client
    fakes = {"stepfunctions": FakeSfn(), "lambda": FakeLambda()}
    monkeypatch.setattr(api, "client", lambda svc, **kw: fakes.get(svc) or real_client(svc, **kw))

    status, body = call(api, ctx, "POST", "/api/cycle/run", headers=key)
    assert status == 200 and body["summary"]["high_risk_wards"] == 8

    sim = {"scenario": "cloudburst", "wards": ["BELLANDUR"]}
    status, body = call(api, ctx, "POST", "/api/simulate", sim, headers=key)
    assert status == 200 and body["published"] == 30 and body["wards"] == ["BELLANDUR"]

    assert "cycle" not in body and warmed == []

    # One click: warm the model, publish, wait for the readings, run the cycle.
    s3 = boto3.client("s3")
    for w in ("A", "B"):
        s3.put_object(Bucket=BUCKET, Key=f"processed/sensors/latest/{w}.json", Body=b"{}")
    monkeypatch.setattr(api, "INGEST_WAIT_S", 0.0)
    status, body = call(api, ctx, "POST", "/api/simulate", {**sim, "run_cycle": True}, headers=key)
    assert status == 200 and body["cycle"]["status"] == "SUCCEEDED" and body["readings_landed"] == 2
    assert warmed == ["civicshield-invoke-model"]

    status, body = call(api, ctx, "POST", "/api/warm", headers=key)
    assert status == 200 and warmed[-1] == "civicshield-invoke-model"
    assert call(api, ctx, "POST", "/api/warm")[0] == 401

    for bad in ({"scenario": "tsunami"}, {"scenario": "heavy", "wards": ["ATLANTIS"]},
                {"scenario": "heavy", "wards": []}):  # fmt: skip
        assert call(api, ctx, "POST", "/api/simulate", bad, headers=key)[0] == 400
