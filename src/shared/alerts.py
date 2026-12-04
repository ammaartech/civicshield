"""Alert only on state change (CLAUDE.md 5.3), so a 15-minute cycle never repeats
the same email.

A change is *notifiable* when the old or new state is serious: level HIGH/SEVERE
or access CRITICAL/CUT_OFF. So escalations into danger and recoveries out of
it are emailed, while LOW <-> MEDIUM wobbles are only recorded. A ward with no
previous state is compared with its dry-weather baseline (level LOW, access from
its normal ETA), so the first cycle only emails wards in flood-caused danger.
For example, Kengeri is ~36 min from a hospital even when dry; that is not news.
"""

from __future__ import annotations

from typing import Any

from .alert_email import group, render_html, render_text, subject_line
from .constants import ACCESS, LEVELS, access_for

SERIOUS_LEVELS = {"HIGH", "SEVERE"}
SERIOUS_ACCESS = {"CRITICAL", "CUT_OFF"}
BASELINE = {"level": "LOW", "access": "GOOD"}


def _direction(order: tuple[str, ...], old: str, new: str) -> str:
    return "worse" if order.index(new) > order.index(old) else "better"


def state_changes(
    previous: dict[str, dict[str, Any]], current: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Notifiable changes, worst first. `previous`/`current` map ward_id ->
    {"level", "access", ...}."""
    changes: list[dict[str, Any]] = []
    for ward, now in current.items():
        before = previous.get(ward) or {
            "level": BASELINE["level"],
            "access": (
                access_for(now["eta_normal_min"])
                if now.get("eta_normal_min") is not None
                else BASELINE["access"]
            ),
        }
        for field, order, serious in (
            ("level", LEVELS, SERIOUS_LEVELS),
            ("access", ACCESS, SERIOUS_ACCESS),
        ):
            old, new = before.get(field) or BASELINE[field], now[field]
            if old != new and (old in serious or new in serious):
                changes.append({
                    "ward_id": ward,
                    "field": field,
                    "from": old,
                    "to": new,
                    "direction": _direction(order, old, new),
                    "severity": order.index(new),
                })  # fmt: skip
    changes.sort(key=lambda c: (c["direction"] != "worse", -c["severity"], c["ward_id"]))
    return changes


def format_email(
    changes: list[dict[str, Any]],
    current: dict[str, dict[str, Any]],
    names: dict[str, str],
    cycle_id: str,
    hospitals_offline: list[str],
    hospital_names: dict[str, str] | None = None,
    dashboard_url: str | None = None,
) -> tuple[str, str, str]:
    """(subject, plain text, HTML) for one digest email per cycle (shared.alert_email).
    SNS subjects max 100 chars, so the subject is kept within that too."""
    hospital_names = hospital_names or {}
    news = group(changes, current, names, hospital_names)
    offline = [hospital_names.get(h, h) for h in hospitals_offline]
    return (
        subject_line(news),
        render_text(news, cycle_id, offline, dashboard_url),
        render_html(news, cycle_id, offline, dashboard_url),
    )
