"""Pure logic: Dijkstra accessibility, feature merging, alert state changes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from shared import physics
from shared.alerts import format_email, state_changes
from shared.constants import FEATURES
from shared.features import fresh, soil_from_moisture, to_csv, to_row, ward_features
from shared.routing import INTRA_WARD_MINUTES, accessibility, build_graph, shortest_times
from shared.xgb_eval import XGBModel

NOW = datetime(2026, 11, 18, 10, 0, tzinfo=UTC)

# ---------------------------------------------------------------- routing (toy graph)
#   A --10-- B --10-- C        hospital in C
#    \______30_______/
TOY = build_graph([
    {"a": "A", "b": "B", "base_minutes": 10},
    {"a": "B", "b": "C", "base_minutes": 10},
    {"a": "A", "b": "C", "base_minutes": 30},
])  # fmt: skip
H_C = [{"hospital_id": "H-C", "ward_id": "C"}]


def test_dijkstra_prefers_cheapest_path() -> None:
    assert shortest_times(TOY, "A", {}, set())["C"] == 20


def test_flooded_destination_costs_more() -> None:
    # entering B costs 10 * (1 + 4 * 0.5) = 30, so A->B->C = 40 > direct 30
    assert shortest_times(TOY, "A", {"B": 0.5}, set())["C"] == 30


def test_impassable_ward_is_routed_around_and_cut_off() -> None:
    r = accessibility(["A", "B", "C"], TOY, H_C, {"B": 0.9})
    assert r["impassable_wards"] == ["B"]
    assert r["wards"]["A"]["eta_flood_min"] == 30.0  # detour around B
    assert r["wards"]["A"]["eta_normal_min"] == 20.0
    assert r["wards"]["A"]["access"] == "STRAINED"  # 30 min is still <= 30
    assert r["wards"]["B"]["access"] == "CUT_OFF"
    assert r["wards"]["C"]["eta_flood_min"] == INTRA_WARD_MINUTES


def test_offline_hospital_means_no_route() -> None:
    r = accessibility(["A", "B", "C"], TOY, H_C, {"C": 0.78})
    assert r["hospitals_offline"] == ["H-C"]
    assert r["wards"]["A"]["access"] == "CUT_OFF"
    assert r["wards"]["A"]["nearest_hospital_normal"] == "H-C"


def test_real_city_cloudburst(static: dict) -> None:
    """Cloudburst over the south-east cell: hospitals there go offline, the cell is
    cut off, neighbours are rerouted (slower), the rest of the city is unaffected."""
    wards = static["wards.json"]["wards"]
    model = XGBModel.load("src/shared/model/flood_xgb.json")
    rows = [to_row(physics.expected_features(w, physics.scenario_for(w["ward_id"], "cloudburst")))
            for w in wards]  # fmt: skip
    probs = dict(zip([w["ward_id"] for w in wards], model.predict(rows), strict=True))
    graph = build_graph(static["graph.json"]["edges"])
    r = accessibility(list(probs), graph, static["hospitals.json"]["hospitals"], probs)
    assert {"H-KORAMANGALA", "H-BELLANDUR"} <= set(r["hospitals_offline"])
    for ward in physics.CLOUDBURST_CELL:
        assert r["wards"][ward]["access"] == "CUT_OFF"
    assert r["wards"]["MALLESHWARAM"]["access"] == "GOOD"
    rerouted = [w for w, a in r["wards"].items()
                if a["eta_flood_min"] and a["eta_flood_min"] > a["eta_normal_min"]]  # fmt: skip
    assert rerouted  # someone's trip got longer


def test_every_ward_reaches_a_hospital_in_clear_weather(static: dict) -> None:
    graph = build_graph(static["graph.json"]["edges"])
    ids = [w["ward_id"] for w in static["wards.json"]["wards"]]
    r = accessibility(ids, graph, static["hospitals.json"]["hospitals"], dict.fromkeys(ids, 0.0))
    assert all(a["eta_flood_min"] == a["eta_normal_min"] for a in r["wards"].values())
    assert r["hospitals_offline"] == [] and r["impassable_wards"] == []


# ---------------------------------------------------------------- features
@pytest.fixture
def bellandur(static: dict) -> dict:
    return next(w for w in static["wards.json"]["wards"] if w["ward_id"] == "BELLANDUR")


def test_dry_weather_without_sensor_uses_virtual_sensor(bellandur: dict) -> None:
    feats, source = ward_features(bellandur, {"rain_3h_mm": 0, "rain_24h_mm": 0}, None, NOW)
    assert source == "estimated"
    assert feats["sensor_water_level_cm"] == 0.0 and feats["rain_3h_mm"] == 0.0
    assert list(feats) == list(FEATURES)


def test_fresh_sensor_overrides_dry_weather(bellandur: dict) -> None:
    sensor = {"ts": (NOW - timedelta(minutes=5)).isoformat(), "water_level_cm": 80,
              "rain_3h_mm": 120, "drain_blockage": 0.55}  # fmt: skip
    feats, source = ward_features(bellandur, {"rain_3h_mm": 1.0, "soil_moisture": 0.23},
                                  sensor, NOW)  # fmt: skip
    assert source == "sensor"
    assert feats["rain_3h_mm"] == 120 and feats["rain_24h_mm"] == 120
    assert feats["sensor_water_level_cm"] == 80 and feats["drain_blockage"] == 0.55


def test_stale_sensor_is_ignored(bellandur: dict) -> None:
    sensor = {"ts": (NOW - timedelta(minutes=45)).isoformat(), "water_level_cm": 80}
    _, source = ward_features(bellandur, {}, sensor, NOW)
    assert source == "estimated"
    assert not fresh({"ts": "garbage"}, NOW) and not fresh(None, NOW)


def test_soil_moisture_normalisation_and_csv() -> None:
    assert soil_from_moisture(0.10) == 0.0 and soil_from_moisture(0.45) == 1.0
    assert soil_from_moisture(None) is None
    assert to_csv([[1.0, 2.5], [0.0, 3.0]]) == "1,2.5\n0,3"


# ---------------------------------------------------------------- alerts
def _state(level: str, access: str = "GOOD") -> dict:
    return {"level": level, "access": access, "flood_prob": 0.5, "eta_flood_min": 12.0,
            "nearest_open_hospital": "H-X"}  # fmt: skip


def test_no_alert_when_nothing_changes() -> None:
    assert state_changes({"A": _state("HIGH")}, {"A": _state("HIGH")}) == []


def test_low_medium_wobble_is_not_emailed() -> None:
    assert state_changes({"A": _state("LOW")}, {"A": _state("MEDIUM")}) == []


def test_escalation_and_recovery_are_emailed_worst_first() -> None:
    prev = {"A": _state("MEDIUM"), "B": _state("SEVERE", "CUT_OFF")}
    cur = {"A": _state("SEVERE", "CUT_OFF"), "B": _state("LOW")}
    changes = state_changes(prev, cur)
    assert [(c["ward_id"], c["field"], c["direction"]) for c in changes] == [
        ("A", "level", "worse"),
        ("A", "access", "worse"),
        ("B", "level", "better"),
        ("B", "access", "better"),
    ]


def test_first_cycle_compares_with_calm_baseline() -> None:
    changes = state_changes({}, {"A": _state("LOW"), "B": _state("HIGH")})
    assert [(c["ward_id"], c["from"], c["to"]) for c in changes] == [("B", "LOW", "HIGH")]


def test_first_cycle_uses_normal_access_as_baseline() -> None:
    far = {**_state("LOW", "CRITICAL"), "eta_normal_min": 36.0, "eta_flood_min": 36.0}
    assert state_changes({}, {"KENGERI": far}) == []


def test_email_digest_is_plain_language_text_and_html() -> None:
    cur = {"A": _state("SEVERE", "CUT_OFF"), "B": _state("HIGH", "STRAINED")}
    cur["A"].update(eta_flood_min=None, flood_prob=0.93)
    cur["B"].update(eta_flood_min=22.4, eta_normal_min=8.0, flood_prob=0.71,
                    nearest_open_hospital="H-J", nearest_hospital_normal="H-B")  # fmt: skip
    names = {"A": "Alpha <x>", "B": "Beta"}
    hospitals = {"H-A": "Alpha Hospital", "H-J": "Jay General", "H-B": "Beta Clinic"}
    subject, text, html = format_email(state_changes({}, cur), cur, names,
                                       "2026-12-04T08:35:00Z", ["H-A"], hospitals,
                                       "https://map.example/?ward=A")  # fmt: skip
    assert subject == "Flood alert: Alpha <x> and Beta need attention" and len(subject) <= 100
    # one entry per ward (level + access changes grouped), worst first, no codes
    assert text.index("Alpha") < text.index("Beta") and text.count("[WORSE]") == 2
    assert "Danger: flooding very likely" in text and "No safe route" in text
    assert "Go to Jay General, about 22 min (usually Beta Clinic, 8 min)" in text
    assert "2:05 pm IST, 4 Dec" in text and "Alpha Hospital" in text
    assert "SEVERE" not in text and "CUT_OFF" not in text
    assert "Alpha &lt;x&gt;" in html and "Alpha <x>" not in html  # escaped
    assert "Open the live map" in html and "https://map.example/?ward=A" in html


def test_email_subject_for_recovery_only() -> None:
    from shared.alert_email import WardNews, subject_line

    news = [WardNews(w, w, False, "LOW", 0.1) for w in ("A", "B", "C", "D")]
    assert subject_line(news) == "Flood update: conditions improving in A, B and 2 more"
