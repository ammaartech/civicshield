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
) -> tuple[str, str]:
    """(subject, body) for one digest email per cycle. SNS subjects max 100 chars."""
    worse = sum(c["direction"] == "worse" for c in changes)
    better = len(changes) - worse
    parts = [f"{worse} ward change(s) worse"] if worse else []
    if better:
        parts.append(f"{better} improved")
    subject = f"CivicShield alert: {', '.join(parts)}"[:100]

    lines = [f"CivicShield flood cycle {cycle_id}", ""]
    for c in changes:
        w = current[c["ward_id"]]
        arrow = "▲" if c["direction"] == "worse" else "▼"
        label = "risk" if c["field"] == "level" else "hospital access"
        detail = f"P(flood)={w['flood_prob']:.2f}"
        if w.get("eta_flood_min") is not None:
            detail += f", ETA {w['eta_flood_min']:.0f} min to {w.get('nearest_open_hospital')}"
        lines.append(
            f"{arrow} {names.get(c['ward_id'], c['ward_id'])}: {label} {c['from']} -> {c['to']}"
            f"  ({detail})"
        )
    if hospitals_offline:
        lines += ["", "Hospitals offline (ward flooded): " + ", ".join(hospitals_offline)]
    lines += ["", "Synthetic academic demo (BNMIT). Not an official warning."]
    return subject, "\n".join(lines)
