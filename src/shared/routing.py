"""Emergency healthcare accessibility: Dijkstra over the 30-ward road graph.

Rules (CLAUDE.md Section 5.3, values in constants.py):
- Travelling into ward v costs base_minutes x (1 + 4 x flood_prob[v]).
- A ward with flood_prob > 0.80 is impassable: routes cannot enter or pass through it,
  and its own residents are CUT_OFF (ambulances cannot get in).
- A hospital whose ward has flood_prob > 0.75 is offline.
- A hospital in the patient's own ward costs INTRA_WARD_MINUTES x (1 + 4p).
- "Normal" = the same search with every probability at 0 and every hospital open.

Pure Python: 30 nodes x 30 single-source searches take well under 10 ms.
"""

from __future__ import annotations

import heapq
from collections import defaultdict
from typing import Any

from .constants import (
    EDGE_FLOOD_FACTOR,
    HOSPITAL_OFFLINE_PROB,
    WARD_IMPASSABLE_PROB,
    access_for,
)

INTRA_WARD_MINUTES = 5.0
Graph = dict[str, list[tuple[str, float]]]


def build_graph(edges: list[dict[str, Any]]) -> Graph:
    adj: Graph = defaultdict(list)
    for e in edges:
        adj[e["a"]].append((e["b"], float(e["base_minutes"])))
        adj[e["b"]].append((e["a"], float(e["base_minutes"])))
    return dict(adj)


def shortest_tree(
    graph: Graph, origin: str, probs: dict[str, float], blocked: set[str]
) -> tuple[dict[str, float], dict[str, str]]:
    """Dijkstra from `origin`: (minutes to every reachable ward, predecessor of each).
    `blocked` wards cannot be entered."""
    dist = {origin: 0.0}
    prev: dict[str, str] = {}
    heap = [(0.0, origin)]
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist.get(u, float("inf")):
            continue
        for v, base in graph.get(u, ()):
            if v in blocked:
                continue
            nd = d + base * (1.0 + EDGE_FLOOD_FACTOR * probs.get(v, 0.0))
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(heap, (nd, v))
    return dist, prev


def shortest_times(
    graph: Graph, origin: str, probs: dict[str, float], blocked: set[str]
) -> dict[str, float]:
    """Minutes from `origin` to every reachable ward. `blocked` wards cannot be entered."""
    return shortest_tree(graph, origin, probs, blocked)[0]


def path_to(prev: dict[str, str], origin: str, target: str) -> list[str]:
    """Wards from `origin` to `target` (inclusive) along a shortest_tree."""
    path = [target]
    while path[-1] != origin:
        path.append(prev[path[-1]])
    return path[::-1]


def _nearest(
    graph: Graph,
    origin: str,
    hospitals: list[dict[str, Any]],
    probs: dict[str, float],
    blocked: set[str],
) -> tuple[str | None, float | None]:
    times = shortest_times(graph, origin, probs, blocked)
    best: tuple[str | None, float | None] = (None, None)
    for h in hospitals:
        w = h["ward_id"]
        if w == origin:
            t = INTRA_WARD_MINUTES * (1.0 + EDGE_FLOOD_FACTOR * probs.get(w, 0.0))
        elif w in times:
            t = times[w]
        else:
            continue
        if best[1] is None or t < best[1]:
            best = (h["hospital_id"], round(t, 1))
    return best


def accessibility(
    ward_ids: list[str],
    graph: Graph,
    hospitals: list[dict[str, Any]],
    probs: dict[str, float],
) -> dict[str, Any]:
    """Per-ward normal vs flood access, plus which hospitals are offline."""
    offline = sorted(h["hospital_id"] for h in hospitals
                     if probs.get(h["ward_id"], 0.0) > HOSPITAL_OFFLINE_PROB)  # fmt: skip
    open_hospitals = [h for h in hospitals if h["hospital_id"] not in offline]
    blocked = {w for w, p in probs.items() if p > WARD_IMPASSABLE_PROB}

    wards: dict[str, dict[str, Any]] = {}
    for w in ward_ids:
        normal_h, normal_eta = _nearest(graph, w, hospitals, {}, set())
        if w in blocked:
            flood_h, flood_eta = None, None
        else:
            flood_h, flood_eta = _nearest(graph, w, open_hospitals, probs, blocked)
        wards[w] = {
            "nearest_hospital_normal": normal_h,
            "eta_normal_min": normal_eta,
            "nearest_open_hospital": flood_h,
            "eta_flood_min": flood_eta,
            "access": access_for(flood_eta),
        }
    return {"wards": wards, "hospitals_offline": offline, "impassable_wards": sorted(blocked)}
