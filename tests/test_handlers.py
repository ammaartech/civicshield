"""Lambda handlers against fake AWS (moto). The model endpoint and Open-Meteo are
patched, so no network is used."""

from __future__ import annotations

import json
from typing import Any

import boto3
import pytest
from conftest import BUCKET, load_handler

from shared import physics
from shared.constants import FEATURES

pytestmark = pytest.mark.usefixtures("aws")


def _s3_json(key: str) -> Any:
    return json.loads(boto3.client("s3").get_object(Bucket=BUCKET, Key=key)["Body"].read())


# ---------------------------------------------------------------- ingest_sensor
def test_ingest_stores_raw_and_latest(ctx) -> None:
    h = load_handler("ingest_sensor")
    out = h.handler({"ward_id": "bellandur", "topic_ward": "BELLANDUR", "water_level_cm": 42,
                     "rain_3h_mm": 90, "received_ms": 1_763_460_000_000}, ctx)  # fmt: skip
    assert out["stored"] is True and out["key"].startswith("raw/sensors/dt=")
    latest = _s3_json("processed/sensors/latest/BELLANDUR.json")
    assert latest["water_level_cm"] == 42 and latest["ts"].endswith("+00:00")


@pytest.mark.parametrize(
    "event",
    [
        {"ward_id": "ATLANTIS", "water_level_cm": 1},
        {"ward_id": "BELLANDUR"},
        {"ward_id": "BELLANDUR", "water_level_cm": -5},
        {"ward_id": "BELLANDUR", "water_level_cm": "deep"},
        {"ward_id": "BELLANDUR", "topic_ward": "HEBBAL", "water_level_cm": 1},
        {"ward_id": "BELLANDUR", "water_level_cm": 1, "drain_blockage": 3},
    ],
)
def test_ingest_rejects_bad_readings(ctx, event: dict) -> None:
    assert load_handler("ingest_sensor").handler(event, ctx)["stored"] is False


# ---------------------------------------------------------------- simulate_scenario
def test_simulate_publishes_one_reading_per_ward(ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    h = load_handler("simulate_scenario")
    sent: list[dict] = []

    class FakeIot:
        def publish(self, topic: str, qos: int, payload: str) -> None:
            sent.append({"topic": topic, **json.loads(payload)})

    monkeypatch.setattr(h, "iot_data", FakeIot)
    out = h.handler({"scenario": "cloudburst", "seed": 1}, ctx)
    assert out["published"] == 30 and len(sent) == 30 and out["published_at"].endswith("+00:00")
    assert set(out["affected_wards"]) == set(physics.CLOUDBURST_CELL)
    b = next(s for s in sent if s["ward_id"] == "BELLANDUR")
    assert b["topic"] == "civicshield/sensors/BELLANDUR" and b["water_level_cm"] > 50


@pytest.mark.parametrize("event", [{"scenario": "tsunami"}, {"scenario": "heavy", "wards": ["X"]}])
def test_simulate_validates_input(ctx, event: dict) -> None:
    with pytest.raises(ValueError):
        load_handler("simulate_scenario").handler(event, ctx)


# ---------------------------------------------------------------- fetch_weather
def _open_meteo(n: int, rain: float) -> list[dict]:
    times = [f"2026-11-{d:02d}T{h:02d}:00" for d in (17, 18) for h in range(24)]
    return [{"hourly": {"time": times, "precipitation": [rain] * 48,
                        "soil_moisture_0_to_1cm": [0.3] * 48}} for _ in range(n)]  # fmt: skip


def test_weather_live_then_fallback(ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    h = load_handler("fetch_weather")
    monkeypatch.setattr(h, "fetch", lambda url: _open_meteo(30, 2.0))
    live = h.handler({"cycle_id": "2026-11-18T10:00:00Z"}, ctx)
    assert live["source"] == "open-meteo"
    assert live["wards"]["BELLANDUR"]["rain_3h_mm"] == 6.0
    assert live["wards"]["BELLANDUR"]["rain_24h_mm"] == 48.0

    def boom(url: str) -> None:
        raise RuntimeError("down")

    monkeypatch.setattr(h, "fetch", boom)
    fallback = h.handler({"cycle_id": "2026-11-18T10:15:00Z"}, ctx)
    assert fallback["source"] == "last-good" and fallback["wards"] == live["wards"]


def test_weather_url_batches_all_wards(static: dict) -> None:
    h = load_handler("fetch_weather")
    url = h.build_url(static["wards.json"]["wards"])
    assert url.count("api.open-meteo.com") == 1 and url.count(",") >= 58


# ---------------------------------------------------------------- full cycle (steps 2-5)
def _cycle(ctx, monkeypatch: pytest.MonkeyPatch, cycle_id: str, weather: dict) -> dict:
    state: dict[str, Any] = {"cycle_id": cycle_id, "input": {"trigger": "test"}, "weather": weather}
    state["features"] = load_handler("build_features").handler(state, ctx)
    model = load_handler("invoke_model")

    def endpoint_down(*_a: Any) -> None:
        raise RuntimeError("endpoint unavailable")

    monkeypatch.setattr(model, "from_endpoint", endpoint_down)  # exercises the fallback
    state["model"] = model.handler(state, ctx)
    state["access"] = load_handler("accessibility").handler(state, ctx)
    return load_handler("persist_and_alert").handler(state, ctx)


def test_cycle_clear_then_cloudburst_then_repeat(ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    dry = {"source": "test", "wards": {}}
    calm = _cycle(ctx, monkeypatch, "2026-11-18T10:00:00Z", dry)
    assert calm["high_risk_wards"] == 0 and calm["alerts_sent"] == 0
    assert calm["model_source"] == "local-fallback"

    # Simulated cloudburst readings land in S3 exactly as ingest_sensor writes them.
    ingest = load_handler("ingest_sensor")
    sim = load_handler("simulate_scenario")
    for r in sim.readings(load_handler("fetch_weather").static_doc(BUCKET, "wards.json")["wards"],
                          "cloudburst", None, seed=3):  # fmt: skip
        ingest.handler(r, ctx)
    storm = _cycle(ctx, monkeypatch, "2026-11-18T10:15:00Z", dry)
    assert storm["wards_by_level"]["SEVERE"] == len(physics.CLOUDBURST_CELL)
    assert {"H-KORAMANGALA", "H-BELLANDUR"} <= set(storm["hospitals_offline"])
    assert storm["alerts_sent"] > 0

    # Same state again: no duplicate alert.
    again = _cycle(ctx, monkeypatch, "2026-11-18T10:30:00Z", dry)
    assert again["alerts_sent"] == 0

    table = boto3.resource("dynamodb").Table("WardRisk")
    latest = table.get_item(Key={"ward_id": "LATEST#BELLANDUR", "ts": "LATEST"})["Item"]
    assert latest["level"] == "SEVERE" and latest["access"] == "CUT_OFF"
    assert "ttl" not in latest  # LATEST items never expire
    history = table.get_item(Key={"ward_id": "BELLANDUR", "ts": "2026-11-18T10:15:00Z"})["Item"]
    assert history["alert_sent"] is True and int(history["ttl"]) > 0
    runs = boto3.resource("dynamodb").Table("CycleRuns").scan()["Items"]
    assert len(runs) == 3 and {r["trigger"] for r in runs} == {"test"}


def test_invoke_model_uses_endpoint_when_healthy(ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    h = load_handler("invoke_model")
    monkeypatch.setattr(h, "from_endpoint", lambda body, n: ([0.5] * n, 120.0))
    out = h.handler({"features": {"rows": [[0] * len(FEATURES)] * 3, "csv": "x"}}, ctx)
    assert out == {"probs": [0.5] * 3, "source": "sagemaker-serverless", "latency_ms": 120,
                   "cold_start": False}  # fmt: skip
    assert h.parse_predictions("0.1,0.2\n0.3") == [0.1, 0.2, 0.3]


def test_invoke_model_warm_ping(ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    h = load_handler("invoke_model")
    seen: list = []
    monkeypatch.setattr(
        h, "from_endpoint", lambda body, n: (seen.append((body, n)) or [0.02], 2500.0)
    )
    assert h.handler({"warm": True}, ctx) == {
        "warmed": True,
        "latency_ms": 2500,
        "cold_start": True,
    }
    assert seen == [(h.WARM_ROW, 1)] and len(h.WARM_ROW.split(",")) == len(FEATURES)


def test_alert_goes_to_verified_ses_subscribers(ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    h = load_handler("persist_and_alert")
    sent: list[dict] = []

    class FakeSes:
        def list_email_identities(self, **_kw: Any) -> dict:
            return {"EmailIdentities": [
                {"IdentityName": "ok@example.com", "IdentityType": "EMAIL_ADDRESS",
                 "VerificationStatus": "SUCCESS", "SendingEnabled": True},
                {"IdentityName": "new@example.com", "IdentityType": "EMAIL_ADDRESS",
                 "VerificationStatus": "PENDING", "SendingEnabled": False},
                {"IdentityName": "example.com", "IdentityType": "DOMAIN",
                 "VerificationStatus": "SUCCESS", "SendingEnabled": True}]}  # fmt: skip

        def send_email(self, **kw: Any) -> None:
            sent.append(kw)

    real = h.client
    monkeypatch.setattr(
        h, "client", lambda svc, **kw: FakeSes() if svc == "sesv2" else real(svc, **kw)
    )
    assert h.send_alert("S", "text", "<b>html</b>", "me@example.com") == "ses"
    (mail,) = sent
    assert mail["Destination"] == {"ToAddresses": ["ok@example.com"]}
    assert mail["FromEmailAddress"] == "CivicShield <me@example.com>"
    assert mail["Content"]["Simple"]["Body"]["Html"]["Data"] == "<b>html</b>"
    # no sender configured -> plain text via SNS, never silently dropped
    assert h.send_alert("S", "text", "<b>html</b>", None) == "sns"


def test_alert_falls_back_to_sns_when_ses_fails(ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    h = load_handler("persist_and_alert")

    class BrokenSes:
        def list_email_identities(self, **_kw: Any) -> dict:
            raise RuntimeError("SES unavailable")

    real = h.client
    monkeypatch.setattr(
        h, "client", lambda svc, **kw: BrokenSes() if svc == "sesv2" else real(svc, **kw)
    )
    assert h.send_alert("S", "text", "html", "me@example.com") == "sns"
