"""Step 5 of PredictCycle: store results and email on state change.

1. BatchGet the 30 LATEST#<ward> items (previous state).
2. Notifiable state changes -> ONE digest email: HTML + text via Amazon SES to
   every verified subscriber; plain text to SNS `civicshield-alerts` if SES is
   not set up (no sender configured) or fails, so an alert is never lost.
3. Batch-write 30 history items (ts = cycle_id) + 30 LATEST items, and one
   CycleRuns summary item.

Idempotent by cycle_id: history and CycleRuns keys come from the cycle_id, so a
retried step overwrites the same items. The email is sent *before* the writes,
so a failure between the two re-sends it on retry rather than losing it
(at-least-once; a duplicate email beats a missed flood warning).
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from statistics import mean
from typing import Any

from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.metrics import MetricUnit

from shared.alerts import format_email, state_changes
from shared.aws import client, dynamodb, env, from_ddb, static_doc, table, to_ddb
from shared.constants import (
    CYCLE_PK,
    LATEST_PREFIX,
    LATEST_SK,
    TTL_DAYS,
    level_for,
)

logger = Logger()
metrics = Metrics()
MAX_RECIPIENTS = 10
SES_SEND_GAP_S = 1.05  # SES sandbox sends at most 1 message per second


def alert_settings() -> dict[str, str]:
    """Optional SSM settings: <prefix>/sender (verified SES address) and
    <prefix>/dashboard-url (link in the email). Missing ones are simply absent."""
    prefix = env("ALERTS_PARAM_PREFIX")
    out = client("ssm").get_parameters(Names=[f"{prefix}/sender", f"{prefix}/dashboard-url"])
    return {p["Name"].rsplit("/", 1)[1]: p["Value"] for p in out["Parameters"]}


def verified_recipients() -> list[str]:
    """Every verified SES email identity. In the SES sandbox an address can only
    receive mail once verified, so the verified identities ARE the subscribers."""
    found, token = [], None
    while True:
        page = client("sesv2").list_email_identities(
            PageSize=100, **({"NextToken": token} if token else {})
        )
        found += [i["IdentityName"] for i in page.get("EmailIdentities", [])
                  if i.get("IdentityType") == "EMAIL_ADDRESS"
                  and i.get("VerificationStatus") == "SUCCESS"
                  and i.get("SendingEnabled", True)]  # fmt: skip
        token = page.get("NextToken")
        if not token:
            return sorted(found)[:MAX_RECIPIENTS]


def send_alert(subject: str, text: str, html: str, sender: str | None) -> str:
    """Send the digest; returns the channel used ("ses" or "sns")."""
    if sender:
        try:
            recipients = verified_recipients()
            for i, to in enumerate(recipients):
                if i:
                    time.sleep(SES_SEND_GAP_S)
                client("sesv2").send_email(
                    FromEmailAddress=f"CivicShield <{sender}>",
                    Destination={"ToAddresses": [to]},
                    Content={"Simple": {
                        "Subject": {"Data": subject, "Charset": "UTF-8"},
                        "Body": {"Text": {"Data": text, "Charset": "UTF-8"},
                                 "Html": {"Data": html, "Charset": "UTF-8"}},
                    }},
                )  # fmt: skip
            if recipients:
                metrics.add_metric(name="AlertEmailsSent", unit=MetricUnit.Count,
                                   value=len(recipients))  # fmt: skip
                return "ses"
            logger.warning("SES sender set but no verified recipients; using SNS")
        except Exception:
            logger.exception("SES send failed; falling back to SNS")
    client("sns").publish(TopicArn=env("TOPIC_ARN"), Subject=subject, Message=text)
    return "sns"


def previous_state(table_name: str, ward_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Previous LATEST#<ward> items, keyed by plain ward id (one BatchGetItem)."""
    keys = [{"ward_id": f"{LATEST_PREFIX}{w}", "ts": LATEST_SK} for w in ward_ids]
    found: dict[str, dict[str, Any]] = {}
    request = {table_name: {"Keys": keys, "ConsistentRead": True}}
    for _ in range(5):  # unprocessed keys are retried (rare at this size)
        out = dynamodb().batch_get_item(RequestItems=request)
        for item in out["Responses"].get(table_name, []):
            found[item["ward_id"].removeprefix(LATEST_PREFIX)] = from_ddb(item)
        request = out.get("UnprocessedKeys") or {}
        if not request:
            break
    return found


def build_current(event: dict[str, Any]) -> dict[str, dict[str, Any]]:
    ward_ids = event["features"]["ward_ids"]
    probs = event["model"]["probs"]
    access = event["access"]["wards"]
    inputs = event["features"]["inputs"]
    current = {}
    for ward, p in zip(ward_ids, probs, strict=True):
        current[ward] = {
            "flood_prob": float(p),
            "level": level_for(float(p)),
            "rain_3h_mm": float(inputs[ward]["rain_3h_mm"]),
            "water_level_cm": float(inputs[ward]["water_level_cm"]),
            "water_source": inputs[ward]["water_source"],
            **access[ward],
        }
    return current


def summary(
    event: dict[str, Any], current: dict[str, dict[str, Any]], alerts: int
) -> dict[str, Any]:
    levels = [w["level"] for w in current.values()]
    etas = [w["eta_flood_min"] for w in current.values() if w["eta_flood_min"] is not None]
    return {
        "wards_by_level": {lv: levels.count(lv) for lv in ("LOW", "MEDIUM", "HIGH", "SEVERE")},
        "high_risk_wards": sum(lv in ("HIGH", "SEVERE") for lv in levels),
        "wards_over_30_min": sum(w["access"] in ("CRITICAL", "CUT_OFF") for w in current.values()),
        "wards_cut_off": sum(w["access"] == "CUT_OFF" for w in current.values()),
        "hospitals_offline": event["access"]["hospitals_offline"],
        "avg_eta_flood_min": round(mean(etas), 1) if etas else None,
        "model_source": event["model"]["source"],
        "model_latency_ms": event["model"]["latency_ms"],
        "model_cold_start": event["model"]["cold_start"],
        "weather_source": event["weather"]["source"],
        "alerts_sent": alerts,
    }


@metrics.log_metrics
@logger.inject_lambda_context
def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    cycle_id = event["cycle_id"]
    ward_table, runs_table = env("WARD_RISK_TABLE"), env("CYCLE_RUNS_TABLE")
    current = build_current(event)
    previous = previous_state(ward_table, list(current))
    changes = state_changes(previous, current)

    channel = None
    if changes:
        bucket = env("BUCKET")
        names = {w["ward_id"]: w["name"] for w in static_doc(bucket, "wards.json")["wards"]}
        hospital_names = {h["hospital_id"]: h["name"]
                          for h in static_doc(bucket, "hospitals.json")["hospitals"]}  # fmt: skip
        settings = alert_settings()
        url = settings.get("dashboard-url")
        link = f"{url.rstrip('/')}/?ward={changes[0]['ward_id']}" if url else None
        subject, text, html = format_email(
            changes, current, names, cycle_id, event["access"]["hospitals_offline"],
            hospital_names, link,
        )  # fmt: skip
        channel = send_alert(subject, text, html, settings.get("sender"))
        logger.info("alert sent", extra={"changes": changes, "channel": channel})
    alerted = {c["ward_id"] for c in changes}

    now = datetime.now(UTC).isoformat(timespec="seconds")
    ttl = int(time.time()) + TTL_DAYS * 86400
    with table(ward_table).batch_writer() as batch:
        for ward, state in current.items():
            item = {**state, "cycle_id": cycle_id, "alert_sent": ward in alerted}
            batch.put_item(Item=to_ddb({**item, "ward_id": ward, "ts": cycle_id, "ttl": ttl}))
            batch.put_item(Item=to_ddb({
                **item,
                "ward_id": f"{LATEST_PREFIX}{ward}",
                "ts": LATEST_SK,
                "updated_at": now,
            }))  # fmt: skip

    result = {**summary(event, current, len(changes)), "alert_channel": channel}
    trigger = (event.get("input") or {}).get("trigger", "manual")
    # The dashboard's alert feed reads these (GET /api/alerts).
    feed = [{k: c[k] for k in ("ward_id", "field", "from", "to", "direction")} for c in changes]
    run = {"pk": CYCLE_PK, "cycle_id": cycle_id, "finished_at": now, "ttl": ttl,
           "trigger": trigger, "changes": feed, **result}  # fmt: skip
    table(runs_table).put_item(Item=to_ddb(run))
    metrics.add_metric(name="AlertsSent", unit=MetricUnit.Count, value=len(changes))
    metrics.add_metric(name="HighRiskWards", unit=MetricUnit.Count,
                       value=result["high_risk_wards"])  # fmt: skip
    return {"cycle_id": cycle_id, **result}
