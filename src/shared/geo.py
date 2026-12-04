"""Small geometry helpers for ward lookup and route timing (pure Python, no deps).

Ward shapes (static/cells.json) are Voronoi cells around the ward centroids,
built in an equirectangular projection (scripts/build_cells.py). So "which ward
is this point in" is exactly "which centroid is nearest" in that projection;
the polygons are only needed to tell whether a point is inside the mapped city.
"""

from __future__ import annotations

import math
from typing import Any

EARTH_KM = 6371.0
LatLon = tuple[float, float]


def haversine_km(a: LatLon, b: LatLon) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_KM * math.asin(math.sqrt(h))


def in_ring(lat: float, lon: float, ring: list[list[float]]) -> bool:
    """Ray casting; `ring` is a GeoJSON ring of [lon, lat] points."""
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


class WardLocator:
    """Point -> ward id, using the same projection the ward cells were built in."""

    def __init__(self, wards: list[dict[str, Any]], cells: dict[str, Any]) -> None:
        lat0 = sum(w["lat"] for w in wards) / len(wards)
        self.k = math.cos(math.radians(lat0))
        self.centroids = [(w["ward_id"], w["lon"] * self.k, w["lat"]) for w in wards]
        self.rings = {
            f["properties"]["ward_id"]: f["geometry"]["coordinates"][0] for f in cells["features"]
        }

    def nearest(self, lat: float, lon: float) -> str:
        x = lon * self.k
        return min(self.centroids, key=lambda c: (c[1] - x) ** 2 + (c[2] - lat) ** 2)[0]

    def inside_city(self, lat: float, lon: float) -> bool:
        return any(in_ring(lat, lon, ring) for ring in self.rings.values())

    def ward_at(self, lat: float, lon: float) -> str | None:
        """Ward containing the point, or None if it is outside the mapped wards."""
        return self.nearest(lat, lon) if self.inside_city(lat, lon) else None


def flood_weighted_minutes(
    coords: list[LatLon],
    seconds: float,
    locate: WardLocator,
    factor: dict[str, float],
) -> tuple[float, list[str]]:
    """Spread a road route's travel time over its length and slow each piece down
    by the flood factor of the ward it runs through.

    Returns (flood-adjusted minutes, wards traversed in order)."""
    pieces = []
    for a, b in zip(coords, coords[1:], strict=False):
        km = haversine_km(a, b)
        if km > 0:
            ward = locate.nearest((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            pieces.append((km, ward))
    total = sum(km for km, _ in pieces)
    if not pieces or total == 0:
        return seconds / 60.0, []
    minutes = sum(seconds / 60.0 * km / total * factor.get(w, 1.0) for km, w in pieces)
    order: list[str] = []
    for _, w in pieces:
        if not order or order[-1] != w:
            order.append(w)
    return minutes, list(dict.fromkeys(order))
