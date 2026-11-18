"""Month-to-date AWS cost report for CivicShield.

Shows real usage *before* credits (the Credit record type is excluded, otherwise
every number is 0 on a credit-funded account). Two views:
  1. Tagged spend (project=civicshield) by service, once the cost allocation tag
     is active (activation takes up to 24 h after the tag first appears).
  2. Whole-account spend by service, as a fallback / sanity check.

Usage: AWS_PROFILE=civicshield python scripts/cost_report.py
"""

from __future__ import annotations

import datetime as dt

import boto3

TAG_KEY = "project"
TAG_VALUE = "civicshield"
NO_CREDITS = {"Not": {"Dimensions": {"Key": "RECORD_TYPE", "Values": ["Credit", "Refund"]}}}


def _period() -> dict[str, str]:
    today = dt.date.today()
    start = today.replace(day=1)
    end = today + dt.timedelta(days=1)  # CE end date is exclusive
    return {"Start": start.isoformat(), "End": end.isoformat()}


def _by_service(ce, flt: dict) -> list[tuple[str, float]]:
    resp = ce.get_cost_and_usage(
        TimePeriod=_period(),
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        Filter=flt,
        GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
    )
    rows: dict[str, float] = {}
    for period in resp["ResultsByTime"]:
        for g in period["Groups"]:
            rows[g["Keys"][0]] = rows.get(g["Keys"][0], 0.0) + float(
                g["Metrics"]["UnblendedCost"]["Amount"]
            )
    return sorted(((k, v) for k, v in rows.items() if abs(v) >= 0.00005), key=lambda r: -r[1])


def _print(title: str, rows: list[tuple[str, float]]) -> None:
    print(f"\n{title}")
    print("-" * len(title))
    if not rows:
        print("  (no usage)")
        return
    for svc, amt in rows:
        print(f"  {svc:<50} ${amt:>9.4f}")
    print(f"  {'TOTAL':<50} ${sum(a for _, a in rows):>9.4f}")


def main() -> None:
    ce = boto3.client("ce", region_name="us-east-1")
    p = _period()
    print(f"CivicShield cost report  {p['Start']} .. {p['End']} (exclusive), credits excluded")

    tagged = {"And": [NO_CREDITS, {"Tags": {"Key": TAG_KEY, "Values": [TAG_VALUE]}}]}
    try:
        _print(f"Tagged {TAG_KEY}={TAG_VALUE}", _by_service(ce, tagged))
    except ce.exceptions.ClientError as exc:  # tag not yet active
        print(f"\nTagged view unavailable: {exc}")

    _print("Whole account", _by_service(ce, NO_CREDITS))
    print(
        "\nRemaining Free-plan credit is not exposed by the Cost Explorer API; "
        "check Billing console > Credits."
    )


if __name__ == "__main__":
    main()
