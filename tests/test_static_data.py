"""Validate data/static/*.json against the spec (CLAUDE.md Section 5.1)."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pytest

from build_graph import MIN_MINUTES, base_minutes, build, haversine_km

STATIC = Path(__file__).resolve().parents[1] / "data" / "static"
HOTSPOTS = {
    "BELLANDUR",
    "VARTHUR",
    "HSR_LAYOUT",
    "BTM_LAYOUT",
    "KORAMANGALA",
    "MAHADEVAPURA",
    "MARATHAHALLI",
    "HEBBAL",
}
WARD_FIELDS = {
    "ward_id",
    "name",
    "lat",
    "lon",
    "elevation_norm",
    "drain_capacity",
    "lake_adjacent",
    "historical_flood_count",
}


def _load(name: str) -> dict:
    return json.loads((STATIC / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def wards() -> list[dict]:
    doc = _load("wards.json")
    assert doc["source"] == "approximate, for academic demo"
    return doc["wards"]


@pytest.fixture(scope="module")
def ward_ids(wards: list[dict]) -> set[str]:
    return {w["ward_id"] for w in wards}


def test_thirty_unique_wards(wards: list[dict], ward_ids: set[str]) -> None:
    assert len(wards) == 30 and len(ward_ids) == 30


def test_ward_fields_and_ranges(wards: list[dict]) -> None:
    for w in wards:
        assert set(w) == WARD_FIELDS, w["ward_id"]
        assert 12.7 < w["lat"] < 13.2 and 77.4 < w["lon"] < 77.85, w["ward_id"]  # Bengaluru
        assert 0 <= w["elevation_norm"] <= 1 and 0 <= w["drain_capacity"] <= 1
        assert isinstance(w["lake_adjacent"], bool)
        assert isinstance(w["historical_flood_count"], int) and w["historical_flood_count"] >= 0


def test_hotspots_are_low_lying_with_flood_history(wards: list[dict]) -> None:
    hot = [w for w in wards if w["ward_id"] in HOTSPOTS]
    cold = [w for w in wards if w["ward_id"] not in HOTSPOTS]
    assert len(hot) == len(HOTSPOTS)
    assert max(w["elevation_norm"] for w in hot) < min(w["elevation_norm"] for w in cold) + 0.1
    assert min(w["historical_flood_count"] for w in hot) >= 5

    # Other wards may flood too (e.g. Sarjapur Road), but hotspots must stand out clearly.
    def mean(ws: list[dict]) -> float:
        return sum(w["historical_flood_count"] for w in ws) / len(ws)

    assert mean(hot) >= 2 * mean(cold)


def test_hospitals_reference_real_wards(ward_ids: set[str]) -> None:
    doc = _load("hospitals.json")
    hospitals = doc["hospitals"]
    assert 8 <= len(hospitals) <= 12
    assert len({h["hospital_id"] for h in hospitals}) == len(hospitals)
    for h in hospitals:
        assert h["ward_id"] in ward_ids
        assert h["hospital_id"] == f"H-{h['ward_id']}"
        assert "(demo)" in h["name"]  # generic, never a real hospital name
        assert h["beds"] > 0
    # the demo needs at least one hospital that can be knocked offline by flooding
    assert any(h["ward_id"] in HOTSPOTS for h in hospitals)


def test_graph_file_matches_generator(wards: list[dict]) -> None:
    """graph.json must be exactly what build_graph.py produces (no hand edits)."""
    assert _load("graph.json") == json.loads(json.dumps(build(wards)))


def test_graph_is_connected_and_valid(ward_ids: set[str]) -> None:
    edges = _load("graph.json")["edges"]
    adj: dict[str, set[str]] = defaultdict(set)
    for e in edges:
        assert e["a"] in ward_ids and e["b"] in ward_ids and e["a"] != e["b"]
        assert e["base_minutes"] >= MIN_MINUTES
        adj[e["a"]].add(e["b"])
        adj[e["b"]].add(e["a"])
    seen, stack = set(), [next(iter(ward_ids))]
    while stack:
        node = stack.pop()
        if node not in seen:
            seen.add(node)
            stack.extend(adj[node])
    assert seen == ward_ids


def test_travel_time_formula() -> None:
    assert base_minutes(0.5) == MIN_MINUTES  # floor of 4 minutes
    assert base_minutes(10.0) == 30.0  # 10 km at 20 km/h
    # Majestic -> MG Road is roughly 3.8 km
    assert 3.3 < haversine_km(12.9767, 77.5713, 12.9756, 77.6066) < 4.3
