"""The alert digest people actually read: one email per cycle, grouped by ward,
in plain words ("Danger: flooding very likely") rather than codes (SEVERE).

Rendered twice from the same facts: an HTML version (sent with Amazon SES) and
a plain-text version (the SES text part, and the SNS fallback). The HTML is
table-based with inline styles, because that is what email clients render.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any

from .constants import (
    ACCESS,
    ACCESS_LABELS,
    ACCESS_MEANING,
    LEVEL_LABELS,
    LEVEL_MEANING,
    LEVELS,
)

IST = timezone(timedelta(hours=5, minutes=30), "IST")

# Same palette as the dashboard (web/src/theme.js).
INK, INK_2, PAPER, CARD, LINE, ACCENT = (
    "#0f1a12",
    "#4f5b52",
    "#f1f3ee",
    "#fcfdfb",
    "#d9dfd4",
    "#1f5f3f",
)
LEVEL_BG = {"LOW": "#d6e2f0", "MEDIUM": "#7fa3cf", "HIGH": "#2f5f9e", "SEVERE": "#12305c"}
ACCESS_BG = {"GOOD": "#dfe7dc", "STRAINED": "#f1b93a", "CRITICAL": "#ec7a32", "CUT_OFF": "#d64545"}
LIGHT_TEXT = {"HIGH", "SEVERE", "CUT_OFF"}
FONT = "font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif"


@dataclass
class WardNews:
    ward_id: str
    name: str
    worse: bool
    level: str
    prob: float
    level_was: str | None = None
    access: str = "GOOD"
    access_was: str | None = None
    hospital: str | None = None
    eta: float | None = None
    normal_hospital: str | None = None
    normal_eta: float | None = None
    notes: list[str] = field(default_factory=list)


def when(cycle_id: str) -> str:
    """'2:05 pm IST, 4 Dec' from an ISO cycle id (UTC)."""
    try:
        t = datetime.fromisoformat(cycle_id.replace("Z", "+00:00")).astimezone(IST)
    except ValueError:
        return cycle_id
    return f"{t.hour % 12 or 12}:{t:%M} {'am' if t.hour < 12 else 'pm'} IST, {t.day} {t:%b}"


def group(
    changes: list[dict[str, Any]],
    current: dict[str, dict[str, Any]],
    names: dict[str, str],
    hospital_names: dict[str, str],
) -> list[WardNews]:
    """One entry per ward that changed, worst news first."""
    out: dict[str, WardNews] = {}
    for c in changes:
        w, now = c["ward_id"], current[c["ward_id"]]
        news = out.get(w) or WardNews(
            ward_id=w,
            name=names.get(w, w),
            worse=False,
            level=now["level"],
            prob=float(now["flood_prob"]),
            access=now["access"],
            hospital=hospital_names.get(now.get("nearest_open_hospital") or "", None),
            eta=now.get("eta_flood_min"),
            normal_hospital=hospital_names.get(now.get("nearest_hospital_normal") or "", None),
            normal_eta=now.get("eta_normal_min"),
        )
        news.worse = news.worse or c["direction"] == "worse"
        if c["field"] == "level":
            news.level_was = c["from"]
        else:
            news.access_was = c["from"]
        out[w] = news
    return sorted(
        out.values(),
        key=lambda n: (not n.worse, -LEVELS.index(n.level), -ACCESS.index(n.access), n.name),
    )


def subject_line(news: list[WardNews]) -> str:
    worse = [n.name for n in news if n.worse]
    better = [n.name for n in news if not n.worse]

    def listed(items: list[str]) -> str:
        if len(items) <= 2:
            return " and ".join(items)
        return f"{items[0]}, {items[1]} and {len(items) - 2} more"

    if worse:
        verb = "needs" if len(worse) == 1 else "need"
        s = f"Flood alert: {listed(worse)} {verb} attention"
    else:
        s = f"Flood update: conditions improving in {listed(better)}"
    return s[:100]


def headline(news: list[WardNews], offline: list[str]) -> str:
    danger = sum(n.level == "SEVERE" for n in news)
    cut = sum(n.access == "CUT_OFF" for n in news)
    worse = sum(n.worse for n in news)
    if danger:
        s = f"{danger} ward{'s are' if danger > 1 else ' is'} now in danger of flooding"
    elif worse:
        s = f"Flood risk has risen in {worse} ward{'s' if worse > 1 else ''}"
    else:
        s = "Conditions are improving"
    extras = []
    if cut:
        extras.append(f"{cut} cut off from hospitals")
    if offline:
        extras.append(f"{len(offline)} hospital{'s' if len(offline) > 1 else ''} closed")
    return s + (f" · {', '.join(extras)}" if extras else "")


def _risk_text(n: WardNews) -> str:
    s = f"{LEVEL_LABELS[n.level]}: {LEVEL_MEANING[n.level]} ({round(n.prob * 100)}%)"
    if n.level_was and n.level_was != n.level:
        s += f" (before: {LEVEL_LABELS[n.level_was]})"
    return s


def _care_text(n: WardNews) -> str:
    if n.access == "CUT_OFF" or n.eta is None:
        s = f"{ACCESS_LABELS['CUT_OFF']}: {ACCESS_MEANING['CUT_OFF']}"
    else:
        s = f"Go to {n.hospital or 'the nearest open hospital'}, about {round(n.eta)} min"
        if n.normal_eta is not None:
            if n.normal_hospital and n.normal_hospital != n.hospital:
                s += f" (usually {n.normal_hospital}, {round(n.normal_eta)} min)"
            elif n.eta - n.normal_eta >= 1:
                s += f" (usually {round(n.normal_eta)} min)"
    if n.access_was and n.access_was != n.access:
        s += f" (before: {ACCESS_LABELS[n.access_was].lower()})"
    return s


def render_text(news: list[WardNews], cycle_id: str, offline: list[str], url: str | None) -> str:
    lines = [
        "CIVICSHIELD FLOOD ALERT",
        headline(news, offline),
        f"Prediction at {when(cycle_id)}",
        "",
    ]
    for n in news:
        lines += [
            f"{'[WORSE]' if n.worse else '[BETTER]'} {n.name}",
            f"  Flood risk: {_risk_text(n)}",
            f"  Hospital:   {_care_text(n)}",
            "",
        ]
    if offline:
        lines += ["Hospitals closed (their ward is flooded):", *(f"  - {h}" for h in offline), ""]
    if url:
        lines += [f"Live map: {url}", ""]
    lines += [
        "What the levels mean: Low = flooding unlikely, Watch = possible, "
        "Warning = likely, Danger = very likely and roads impassable.",
        "Synthetic academic demo (BNMIT). Not an official warning.",
    ]
    return "\n".join(lines)


def _chip(text: str, bg: str, light: bool) -> str:
    color = "#ffffff" if light else INK
    return (f'<span style="display:inline-block;padding:3px 10px;border-radius:99px;'
            f'background:{bg};color:{color};{FONT};font-size:12px;font-weight:600;'
            f'letter-spacing:.02em">{escape(text)}</span>')  # fmt: skip


def _ward_row(n: WardNews) -> str:
    arrow, arrow_color = ("&#9650; Worse", "#a1252a") if n.worse else ("&#9660; Better", ACCENT)
    level_chip = _chip(LEVEL_LABELS[n.level], LEVEL_BG[n.level], n.level in LIGHT_TEXT)
    access_chip = _chip(ACCESS_LABELS[n.access], ACCESS_BG[n.access], n.access in LIGHT_TEXT)
    risk = escape(LEVEL_MEANING[n.level].capitalize()) + f" &middot; <b>{round(n.prob * 100)}%</b>"
    if n.level_was and n.level_was != n.level:
        risk += f' <span style="color:{INK_2}">(was {escape(LEVEL_LABELS[n.level_was])})</span>'
    if n.access == "CUT_OFF" or n.eta is None:
        care = "Ambulances cannot get through. Move to higher ground and call 112."
        care_html = f'<span style="color:#a1252a;font-weight:600">{escape(care)}</span>'
    else:
        care_html = (f"Go to <b>{escape(n.hospital or 'the nearest open hospital')}</b>"
                     f" &middot; <b>{round(n.eta)} min</b>")  # fmt: skip
        if n.normal_eta is not None:
            usual = ""
            if n.normal_hospital and n.normal_hospital != n.hospital:
                usual = f"usually {escape(n.normal_hospital)}, {round(n.normal_eta)} min"
            elif n.eta - n.normal_eta >= 1:
                usual = f"usually {round(n.normal_eta)} min"
            if usual:
                care_html += f' <span style="color:{INK_2}">({usual})</span>'
    return f"""
<tr><td style="padding:16px 20px;border-top:1px solid {LINE}">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
    <td style="{FONT};font-size:17px;font-weight:600;color:{INK}">{escape(n.name)}</td>
    <td align="right" style="{FONT};font-size:12px;font-weight:600;color:{arrow_color}">{arrow}</td>
  </tr></table>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:10px">
    <tr><td width="110" valign="top" style="padding:4px 0">{level_chip}</td>
        <td style="{FONT};font-size:14px;color:{INK};padding:4px 0">{risk}</td></tr>
    <tr><td width="110" valign="top" style="padding:4px 0">{access_chip}</td>
        <td style="{FONT};font-size:14px;color:{INK};padding:4px 0">{care_html}</td></tr>
  </table>
</td></tr>"""


def render_html(news: list[WardNews], cycle_id: str, offline: list[str], url: str | None) -> str:
    rows = "".join(_ward_row(n) for n in news)
    banner_bg = "#12305c" if any(n.level == "SEVERE" for n in news) else (
        "#2f5f9e" if any(n.worse for n in news) else ACCENT)  # fmt: skip
    closed = ""
    if offline:
        items = "".join(f"<li style='margin:2px 0'>{escape(h)}</li>" for h in offline)
        closed = f"""
<tr><td style="padding:16px 20px;border-top:1px solid {LINE};{FONT};font-size:14px;color:{INK}">
  <b>Hospitals closed</b> <span style="color:{INK_2}">(their ward is flooded)</span>
  <ul style="margin:6px 0 0;padding-left:20px">{items}</ul>
</td></tr>"""
    button = ""
    if url:
        button = f"""
<tr><td align="center" style="padding:22px 20px 8px">
  <a href="{escape(url, quote=True)}"
     style="display:inline-block;padding:13px 28px;border-radius:99px;background:{ACCENT};
            color:#ffffff;{FONT};font-size:14px;font-weight:600;text-decoration:none">
     Open the live map</a>
</td></tr>"""
    legend = " &nbsp; ".join(
        f"{_chip(LEVEL_LABELS[lv], LEVEL_BG[lv], lv in LIGHT_TEXT)} "
        f"<span style='color:{INK_2}'>{escape(LEVEL_MEANING[lv].split(',')[0])}</span>"
        for lv in LEVELS
    )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>CivicShield flood alert</title></head>
<body style="margin:0;padding:0;background:{PAPER}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER}">
<tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0"
       style="max-width:600px;width:100%;background:{CARD};border-radius:16px;overflow:hidden">
  <tr><td style="background:{banner_bg};padding:22px 20px">
    <div style="{FONT};font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#cfe0d6">
      CivicShield &middot; Bengaluru flood watch</div>
    <div style="{FONT};font-size:22px;line-height:1.3;font-weight:600;color:#ffffff;margin-top:6px">
      {escape(headline(news, offline))}</div>
    <div style="{FONT};font-size:13px;color:#cfe0d6;margin-top:6px">
      Prediction at {escape(when(cycle_id))}</div>
  </td></tr>
  {rows}
  {closed}
  {button}
  <tr><td style="padding:18px 20px;border-top:1px solid {LINE};{FONT};font-size:12px;
                 line-height:2;color:{INK_2}">
    <b style="color:{INK}">What the levels mean</b><br>{legend}<br>
    Synthetic academic demo (BNMIT). Not an official warning.
    You get this because you subscribed on the CivicShield dashboard.
  </td></tr>
</table>
</td></tr></table>
</body></html>"""
