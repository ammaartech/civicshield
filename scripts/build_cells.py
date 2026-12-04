"""Build the approximate ward shapes: web/src/data/wardCells.json for the dashboard
map, and the same file as data/static/cells.json for the API (ward lookup for a
dropped pin, and the flooded areas a road route must avoid).

The data has ward centroids, not official BBMP boundaries, so each ward is
drawn as its Voronoi cell (every point closer to that centroid than to any
other), clipped to the wards' convex hull pushed out by HULL_MARGIN. The file is
labelled "approximate" and the dashboard says so too.

Deterministic, so re-running only changes the file when wards.json changed.
Usage: py tasks.py build-cells
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull, Voronoi

ROOT = Path(__file__).resolve().parents[1]
WARDS = ROOT / "data" / "static" / "wards.json"
OUTPUTS = (
    ROOT / "web" / "src" / "data" / "wardCells.json",
    ROOT / "data" / "static" / "cells.json",
)
HULL_MARGIN = 1.35  # scale of the clip hull around its centre


Point = tuple[float, float]


def _clip(subject: list[Point], clip: list[Point]) -> list[Point]:
    """Sutherland-Hodgman: clip polygon `subject` to convex polygon `clip` (CCW)."""

    def inside(p: Point, a: Point, b: Point) -> bool:
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= 0

    def cross(p: Point, q: Point, a: Point, b: Point) -> Point:
        x1, y1, x2, y2 = p[0], p[1], q[0], q[1]
        x3, y3, x4, y4 = a[0], a[1], b[0], b[1]
        den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
        return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))

    out = subject
    for i in range(len(clip)):
        a, b = clip[i], clip[(i + 1) % len(clip)]
        inp, out = out, []
        for j in range(len(inp)):
            p, q = inp[j], inp[(j + 1) % len(inp)]
            if inside(q, a, b):
                if not inside(p, a, b):
                    out.append(cross(p, q, a, b))
                out.append(q)
            elif inside(p, a, b):
                out.append(cross(p, q, a, b))
        if not out:
            break
    return out


def build(wards: list[dict]) -> dict:
    lat0 = sum(w["lat"] for w in wards) / len(wards)
    k = math.cos(math.radians(lat0))  # equirectangular: keep angles right locally
    pts = np.array([[w["lon"] * k, w["lat"]] for w in wards])
    centre = pts.mean(axis=0)

    hull = pts[ConvexHull(pts).vertices]  # counter-clockwise
    clip = [tuple(centre + (p - centre) * HULL_MARGIN) for p in hull]

    far = 10.0  # dummy points far away make every real cell finite
    dummies = centre + np.array([[far, far], [far, -far], [-far, far], [-far, -far]])
    vor = Voronoi(np.vstack([pts, dummies]))

    features = []
    for i, w in enumerate(wards):
        region = vor.regions[vor.point_region[i]]
        cell = [tuple(vor.vertices[v]) for v in region]
        c = np.array(cell).mean(axis=0)
        cell.sort(key=lambda p: math.atan2(p[1] - c[1], p[0] - c[0]))  # CCW
        poly = _clip(cell, clip)
        ring = [[round(x / k, 5), round(y, 5)] for x, y in poly]
        ring.append(ring[0])
        features.append({
            "type": "Feature",
            "properties": {"ward_id": w["ward_id"], "name": w["name"]},
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        })  # fmt: skip
    return {
        "type": "FeatureCollection",
        "source": "approximate Voronoi cells around ward centroids (not official boundaries)",
        "features": features,
    }


def main() -> None:
    wards = json.loads(WARDS.read_text(encoding="utf-8"))["wards"]
    text = json.dumps(build(wards), separators=(",", ":")) + "\n"
    for out in OUTPUTS:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"wrote {out} ({len(wards)} cells)")


if __name__ == "__main__":
    main()
