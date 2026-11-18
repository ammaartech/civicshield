"""Build data/static/graph.json (ward adjacency) from data/static/wards.json.

Each ward is linked to its K nearest wards (undirected). Travel time per edge:
    base_minutes = max(MIN_MINUTES, haversine_km / SPEED_KMH * 60)
If the k-NN graph is not connected, the closest pair between components is
linked until it is. Output is deterministic (sorted), so re-running it only
changes graph.json when wards.json changed.

Usage: py tasks.py build-graph   (or: python scripts/build_graph.py)
"""

from __future__ import annotations

import json
import math
from itertools import combinations
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "data" / "static"
SPEED_KMH = 20.0
MIN_MINUTES = 4.0
K_NEAREST = 4
EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def base_minutes(km: float) -> float:
    return round(max(MIN_MINUTES, km / SPEED_KMH * 60), 1)


def _components(ids: list[str], edges: set[tuple[str, str]]) -> list[set[str]]:
    adj: dict[str, set[str]] = {i: set() for i in ids}
    for a, b in edges:
        adj[a].add(b)
        adj[b].add(a)
    seen: set[str] = set()
    comps = []
    for start in ids:
        if start in seen:
            continue
        comp, stack = set(), [start]
        while stack:
            node = stack.pop()
            if node not in comp:
                comp.add(node)
                stack.extend(adj[node] - comp)
        seen |= comp
        comps.append(comp)
    return comps


def build(wards: list[dict], k: int = K_NEAREST) -> dict:
    by_id = {w["ward_id"]: w for w in wards}
    ids = sorted(by_id)
    dist = {
        (a, b): haversine_km(by_id[a]["lat"], by_id[a]["lon"], by_id[b]["lat"], by_id[b]["lon"])
        for a, b in combinations(ids, 2)
    }

    def d(a: str, b: str) -> float:
        return dist[(a, b) if a < b else (b, a)]

    edges: set[tuple[str, str]] = set()
    for a in ids:
        for b in sorted((x for x in ids if x != a), key=lambda x: (d(a, x), x))[:k]:
            edges.add((min(a, b), max(a, b)))

    comps = _components(ids, edges)
    while len(comps) > 1:  # join the closest pair across the first component's boundary
        a, b = min(((x, y) for x in comps[0] for y in set(ids) - comps[0]), key=lambda p: d(*p))
        edges.add((min(a, b), max(a, b)))
        comps = _components(ids, edges)

    return {
        "source": "derived from wards.json by scripts/build_graph.py",
        "method": (
            f"{k}-nearest-neighbour ward adjacency (undirected); "
            f"base_minutes = max({MIN_MINUTES:g}, haversine_km / {SPEED_KMH:g} km/h * 60)"
        ),
        "speed_kmh": SPEED_KMH,
        "min_minutes": MIN_MINUTES,
        "edges": [
            {"a": a, "b": b, "km": round(d(a, b), 2), "base_minutes": base_minutes(d(a, b))}
            for a, b in sorted(edges)
        ],
    }


def main() -> None:
    wards = json.loads((STATIC / "wards.json").read_text(encoding="utf-8"))["wards"]
    graph = build(wards)
    out = STATIC / "graph.json"
    out.write_text(json.dumps(graph, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out.name}: {len(wards)} wards, {len(graph['edges'])} edges")


if __name__ == "__main__":
    main()
