"""Route from any point in the city to the nearest hospital that still works.

Two layers, so the answer stays faithful to the flood model:

1. Dijkstra over the 30-ward graph (shared.routing, same rules as every cycle)
   ranks the open hospitals. Impassable wards (flood_prob > 0.80) are never
   entered, offline hospitals (their ward > 0.75) are skipped, and every ward a
   route enters slows it by (1 + 4 x flood_prob).
2. For the best candidates, a road router (AWS Location Service in production)
   draws the real driving route from the exact point, told to avoid the
   impassable wards' areas. Its live travel time is slowed down the same way,
   ward by ward along the route, so road and graph ETAs mean the same thing.

Without a road router (or if it fails) the route is drawn ward to ward, through
the centres Dijkstra picked, and labelled as approximate.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from .constants import (
    CITY_SPEED_KMH,
    EDGE_FLOOD_FACTOR,
    HOSPITAL_OFFLINE_PROB,
    WARD_IMPASSABLE_PROB,
    level_for,
)
from .geo import LatLon, WardLocator, flood_weighted_minutes, haversine_km
from .routing import build_graph, path_to, shortest_tree


@dataclass
class RoadRoute:
    coords: list[LatLon]  # (lat, lon) along the road
    seconds: float  # router's live driving time
    meters: float


# (origin, destination, polygons to avoid as GeoJSON rings) -> route or None
RoadFn = Callable[[LatLon, LatLon, list[list[list[float]]]], RoadRoute | None]


class OutsideCity(ValueError):
    pass


def _leg_min(a: LatLon, b: LatLon) -> float:
    return max(1.0, haversine_km(a, b) / CITY_SPEED_KMH * 60.0)


def _graph_options(
    origin: LatLon,
    origin_ward: str,
    graph: dict[str, list[tuple[str, float]]],
    centre: dict[str, LatLon],
    hospitals: list[dict[str, Any]],
    probs: dict[str, float],
    blocked: set[str],
) -> list[dict[str, Any]]:
    """Every reachable hospital with its ward-graph ETA from the exact point, best first."""
    slow = {w: 1.0 + EDGE_FLOOD_FACTOR * p for w, p in probs.items()}
    dist, prev = shortest_tree(graph, origin_ward, probs, blocked)
    out = []
    for h in hospitals:
        where = (h["lat"], h["lon"])
        hw = h["ward_id"]
        if hw == origin_ward:
            eta, path = _leg_min(origin, where) * slow.get(hw, 1.0), [hw]
        elif hw in dist:
            eta = (
                _leg_min(origin, centre[origin_ward]) * slow.get(origin_ward, 1.0)
                + dist[hw]
                + _leg_min(centre[hw], where) * slow.get(hw, 1.0)
            )
            path = path_to(prev, origin_ward, hw)
        else:
            continue
        line = [origin, *(centre[w] for w in path[1:]), where]
        out.append({"hospital": h, "eta_min": eta, "wards": path, "line": line})
    return sorted(out, key=lambda o: o["eta_min"])


def plan(
    lat: float,
    lon: float,
    *,
    wards: list[dict[str, Any]],
    cells: dict[str, Any],
    edges: list[dict[str, Any]],
    hospitals: list[dict[str, Any]],
    probs: dict[str, float],
    road: RoadFn | None = None,
    candidates: int = 2,
) -> dict[str, Any]:
    locate = WardLocator(wards, cells)
    origin_ward = locate.ward_at(lat, lon)
    if origin_ward is None:
        raise OutsideCity("that point is outside the 30 mapped wards")
    origin: LatLon = (lat, lon)
    names = {w["ward_id"]: w["name"] for w in wards}
    centre = {w["ward_id"]: (w["lat"], w["lon"]) for w in wards}
    graph = build_graph(edges)
    slow = {w: 1.0 + EDGE_FLOOD_FACTOR * p for w, p in probs.items()}
    blocked = {w for w, p in probs.items() if p > WARD_IMPASSABLE_PROB}
    offline = {h["hospital_id"] for h in hospitals
               if probs.get(h["ward_id"], 0.0) > HOSPITAL_OFFLINE_PROB}  # fmt: skip
    avoid = [locate.rings[w] for w in sorted(blocked) if w in locate.rings]
    p0 = probs.get(origin_ward, 0.0)

    def finish(option: dict[str, Any], flood: bool, routed: RoadRoute | None) -> dict[str, Any]:
        h = option["hospital"]
        leg: dict[str, Any] = {
            "hospital_id": h["hospital_id"],
            "hospital_name": h.get("name", h["hospital_id"]),
            "hospital_lat": h["lat"],
            "hospital_lon": h["lon"],
            "wards": option["wards"],
        }
        if routed is None:
            leg.update(eta_min=option["eta_min"], distance_km=None, source="ward-graph",
                       geometry=[list(p) for p in option["line"]])  # fmt: skip
            return leg
        if flood:
            minutes, crossed = flood_weighted_minutes(routed.coords, routed.seconds, locate, slow)
        else:
            minutes, crossed = routed.seconds / 60.0, option["wards"]
        leg.update(eta_min=minutes, drive_min=routed.seconds / 60.0, source="aws-location",
                   distance_km=routed.meters / 1000.0, wards=crossed or option["wards"],
                   geometry=[[round(a, 5), round(b, 5)] for a, b in routed.coords])  # fmt: skip
        return leg

    def via_road(option: dict[str, Any], areas: list) -> RoadRoute | None:
        if road is None:
            return None
        h = option["hospital"]
        try:
            return road(origin, (h["lat"], h["lon"]), areas)
        except Exception:  # noqa: BLE001 - a road-router failure must not lose the route
            return None

    # Dry-weather reference: every hospital open, nothing flooded.
    normal_opts = _graph_options(origin, origin_ward, graph, centre, hospitals, {}, set())
    result: dict[str, Any] = {
        "origin": {"lat": lat, "lon": lon, "ward_id": origin_ward,
                   "ward_name": names[origin_ward], "flood_prob": p0, "level": level_for(p0)},
        "avoided_wards": sorted(blocked),
        "hospitals_offline": sorted(offline),
        "route": None,
        "alternatives": [],
    }  # fmt: skip

    if origin_ward in blocked:
        result.update(status="CUT_OFF", message=(
            f"{names[origin_ward]} is flooded and impassable: ambulances cannot get in. "
            "Move to higher ground and call 112."))  # fmt: skip
        flood_opts: list[dict[str, Any]] = []
    else:
        open_h = [h for h in hospitals if h["hospital_id"] not in offline]
        flood_opts = _graph_options(origin, origin_ward, graph, centre, open_h, probs, blocked)
        if not flood_opts:
            result.update(
                status="NO_OPEN_HOSPITAL",
                message="No open hospital can be reached from here right now.",
            )

    if flood_opts:
        top = flood_opts[:candidates]
        with ThreadPoolExecutor(max_workers=len(top)) as pool:  # router calls in parallel
            roads = list(pool.map(lambda opt: via_road(opt, avoid), top))
        tried = [finish(opt, True, r) for opt, r in zip(top, roads, strict=True)]
        best = min(tried, key=lambda leg: leg["eta_min"])
        result.update(status="OK", route=best, message="")
        result["alternatives"] = [
            {k: leg[k] for k in ("hospital_id", "hospital_name", "eta_min", "source")}
            for leg in tried if leg is not best
        ]  # fmt: skip

    normal_opt = normal_opts[0]
    best = result["route"]
    if (best and best["source"] == "aws-location" and not blocked
            and best["hospital_id"] == normal_opt["hospital"]["hospital_id"]):  # fmt: skip
        # Same road and nothing to avoid: reuse it instead of asking the router again.
        normal = {**best, "eta_min": best["drive_min"]}
    else:
        normal = finish(normal_opt, False, via_road(normal_opt, []))
    result["normal"] = normal

    if best:
        result["rerouted"] = best["hospital_id"] != normal["hospital_id"]
        result["delay_min"] = best["eta_min"] - normal["eta_min"]
    for leg in (result["route"], result["normal"], *result["alternatives"]):
        if leg:
            for k in ("eta_min", "drive_min", "distance_km"):
                if leg.get(k) is not None:
                    leg[k] = round(leg[k], 1)
    if result.get("delay_min") is not None:
        result["delay_min"] = round(result["delay_min"], 1)
    return result
