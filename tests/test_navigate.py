"""Point-to-hospital routing: ward lookup, Dijkstra paths, road + flood timing."""

from __future__ import annotations

from typing import Any

import pytest

from shared import physics
from shared.geo import WardLocator, flood_weighted_minutes, haversine_km, in_ring
from shared.navigate import OutsideCity, RoadRoute, plan
from shared.routing import build_graph, path_to, shortest_tree

KORAMANGALA = (12.9352, 77.6245)


@pytest.fixture
def city(static: dict) -> dict[str, Any]:
    return {
        "wards": static["wards.json"]["wards"],
        "cells": static["cells.json"],
        "edges": static["graph.json"]["edges"],
        "hospitals": static["hospitals.json"]["hospitals"],
    }


def cloudburst_probs(wards: list[dict]) -> dict[str, float]:
    probs = {w["ward_id"]: (0.92 if w["ward_id"] in physics.CLOUDBURST_CELL else 0.3)
             for w in wards}  # fmt: skip
    probs["KORAMANGALA"] = 0.78  # its hospital closes (> 0.75) but it stays passable
    return probs


def test_path_follows_predecessors() -> None:
    g = build_graph([{"a": "A", "b": "B", "base_minutes": 5},
                     {"a": "B", "b": "C", "base_minutes": 5},
                     {"a": "A", "b": "C", "base_minutes": 20}])  # fmt: skip
    dist, prev = shortest_tree(g, "A", {}, set())
    assert dist["C"] == 10 and path_to(prev, "A", "C") == ["A", "B", "C"]
    dist, prev = shortest_tree(g, "A", {}, {"B"})  # B impassable: take the long edge
    assert dist["C"] == 20 and path_to(prev, "A", "C") == ["A", "C"]


def test_geometry_helpers(city: dict) -> None:
    assert haversine_km((12.97, 77.59), (12.97, 77.59)) == 0
    assert 10 < haversine_km((12.97, 77.59), (13.07, 77.59)) < 12
    square = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]
    assert in_ring(0.5, 0.5, square) and not in_ring(1.5, 0.5, square)
    locate = WardLocator(city["wards"], city["cells"])
    assert locate.ward_at(*KORAMANGALA) == "KORAMANGALA"
    for w in city["wards"]:  # every centroid lies in its own cell
        assert locate.ward_at(w["lat"], w["lon"]) == w["ward_id"]
    assert locate.ward_at(13.6, 77.5) is None


def test_flood_slows_road_time_ward_by_ward(city: dict) -> None:
    locate = WardLocator(city["wards"], city["cells"])
    line = [KORAMANGALA, (12.9271, 77.5920)]  # Koramangala -> Jayanagar
    dry, crossed = flood_weighted_minutes(line, 600, locate, {})
    assert dry == pytest.approx(10.0) and crossed == ["BTM_LAYOUT"]  # midpoint ward
    wet, _ = flood_weighted_minutes(line, 600, locate, {w: 3.0 for w in crossed})
    assert wet == pytest.approx(30.0)


def test_clear_weather_goes_to_the_nearest_hospital(city: dict) -> None:
    out = plan(*KORAMANGALA, probs={}, **city)
    assert out["status"] == "OK" and out["origin"]["ward_id"] == "KORAMANGALA"
    assert out["route"]["hospital_id"] == "H-KORAMANGALA" == out["normal"]["hospital_id"]
    assert out["route"]["source"] == "ward-graph" and not out["rerouted"]


def test_cloudburst_reroutes_around_flooded_wards(city: dict) -> None:
    probs = cloudburst_probs(city["wards"])
    out = plan(*KORAMANGALA, probs=probs, **city)
    r = out["route"]
    assert out["status"] == "OK" and out["rerouted"] and out["delay_min"] > 0
    assert r["hospital_id"] not in out["hospitals_offline"]
    assert "H-KORAMANGALA" in out["hospitals_offline"]
    assert not set(r["wards"][1:]) & set(out["avoided_wards"])  # never enters a flooded ward
    assert r["geometry"][0] == list(KORAMANGALA)


def test_flooded_origin_is_cut_off(city: dict) -> None:
    varthur = next(w for w in city["wards"] if w["ward_id"] == "VARTHUR")
    out = plan(varthur["lat"], varthur["lon"], probs=cloudburst_probs(city["wards"]), **city)
    assert out["status"] == "CUT_OFF" and out["route"] is None and "112" in out["message"]
    assert out["normal"]["hospital_id"]  # still says where help usually is


def test_outside_city_is_refused(city: dict) -> None:
    with pytest.raises(OutsideCity):
        plan(13.6, 77.5, probs={}, **city)


def test_road_router_is_used_and_told_what_to_avoid(city: dict) -> None:
    calls: list[tuple] = []

    def road(origin, dest, avoid) -> RoadRoute:
        calls.append((origin, dest, len(avoid)))
        mid = ((origin[0] + dest[0]) / 2, (origin[1] + dest[1]) / 2)
        return RoadRoute([origin, mid, dest], 900.0, 7000.0)

    probs = cloudburst_probs(city["wards"])
    out = plan(*KORAMANGALA, probs=probs, road=road, **city)
    blocked = sum(p > 0.8 for p in probs.values())
    assert out["route"]["source"] == "aws-location" and out["route"]["distance_km"] == 7.0
    assert out["route"]["drive_min"] == 15.0 and out["route"]["eta_min"] > 15.0  # flood-slowed
    assert [c[2] for c in calls[:2]] == [blocked, blocked]  # flooded wards avoided
    assert calls[-1][2] == 0 and out["normal"]["eta_min"] == 15.0  # dry route avoids nothing


def test_road_failure_falls_back_to_ward_graph(city: dict) -> None:
    def broken(*_a: Any) -> RoadRoute:
        raise RuntimeError("router down")

    out = plan(*KORAMANGALA, probs={}, road=broken, **city)
    assert out["status"] == "OK" and out["route"]["source"] == "ward-graph"
