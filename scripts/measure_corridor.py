"""Measure signal spacing and turn-bay lengths from the OpenStreetMap snapshots in data/osm.

Signal positions come from GDOT's signal inventory (sigopsmetrics.dot.ga.gov, read September 2026),
matched to the nearest node of the connected SR 120 carriageway. Spacing is the shortest path along
the road. The lane table lists every mapped change in lane count between signals; the bay lengths in
src/old_milton/network.py were read from it.

Usage: python scripts/measure_corridor.py
"""

from __future__ import annotations

import gzip
import heapq
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
SIGNALS = {
    "North Point Parkway": (34.06766, -84.26136), "Cotton Creek Drive": (34.06455, -84.25303),
    "Vista Forest Drive": (34.06176, -84.24568), "Park Bridge Parkway": (34.06049, -84.24135),
    "Parkview Lane": (34.05923, -84.23621), "State Bridge Way": (34.05786, -84.23279),
    "Kimball Bridge Road": (34.0558344, -84.2310684),
}
ROAD = {"Old Milton Parkway", "State Bridge Road"}


def load():
    nodes, ways = {}, {}
    for path in sorted((DATA / "osm").glob("*.osm.gz")):
        root = ET.parse(gzip.open(path)).getroot()
        for n in root.findall("node"):
            nodes[n.get("id")] = (float(n.get("lat")), float(n.get("lon")))
        for w in root.findall("way"):
            tags = {t.get("k"): t.get("v") for t in w.findall("tag")}
            if tags.get("highway") == "trunk" and tags.get("name") in ROAD:
                ways[w.get("id")] = (tags, [r.get("ref") for r in w.findall("nd")])
    return nodes, {k: (t, [n for n in refs if n in nodes]) for k, (t, refs) in ways.items()}


def distance(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def spacing(nodes, ways) -> list[float]:
    graph = {}
    for _, refs in ways.values():
        for a, b in zip(refs, refs[1:], strict=False):
            d = distance(nodes[a], nodes[b])
            graph.setdefault(a, []).append((b, d))
            graph.setdefault(b, []).append((a, d))

    def nearest(point, among):
        return min(among, key=lambda n: (nodes[n][0] - point[0]) ** 2 + (nodes[n][1] - point[1]) ** 2)

    # The two carriageways are separate; use the one that carries the State Bridge Way signal.
    seen, stack = set(), [nearest(SIGNALS["State Bridge Way"], graph)]
    while stack:
        n = stack.pop()
        if n not in seen:
            seen.add(n)
            stack += [m for m, _ in graph[n]]
    stops = [nearest(point, seen) for point in SIGNALS.values()]

    def shortest(a, b):
        heap, done = [(0.0, a)], set()
        while heap:
            d, n = heapq.heappop(heap)
            if n == b:
                return d
            if n not in done:
                done.add(n)
                for m, w in graph[n]:
                    heapq.heappush(heap, (d + w, m))
        raise ValueError("signals are not connected")

    return [round(shortest(a, b), 1) for a, b in zip(stops, stops[1:], strict=False)]


def lane_table(nodes, ways, lengths) -> list[tuple]:
    """(direction, start, end, lanes, turn lanes) in meters east of North Point Parkway."""
    points = list(SIGNALS.values())
    chain = [0.0]
    for length in lengths:
        chain.append(chain[-1] + length)

    def plane(p):
        east = math.radians(p[1] + 84.26) * 6371000 * math.cos(math.radians(34.06))
        return east, math.radians(p[0] - 34.06) * 6371000

    def along(point):
        x, y = plane(point)
        best = (math.inf, 0.0)
        for i in range(6):
            (x0, y0), (x1, y1) = plane(points[i]), plane(points[i + 1])
            dx, dy = x1 - x0, y1 - y0
            t = ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)
            t = min(max(t, -1 if i == 0 else 0), 2 if i == 5 else 1)
            gap = math.hypot(x - x0 - t * dx, y - y0 - t * dy)
            best = min(best, (gap, chain[i] + t * (chain[i + 1] - chain[i])))
        return best[1]

    rows = []
    for tags, refs in ways.values():
        a, b = along(nodes[refs[0]]), along(nodes[refs[-1]])
        if -400 < min(a, b) and max(a, b) < 3380 and abs(a - b) > 1:
            rows.append(("EB" if b > a else "WB", round(min(a, b)), round(max(a, b)), tags.get("lanes", "?"),
                         tags.get("turn:lanes", "")))
    return sorted(rows)


def main():
    nodes, ways = load()
    lengths = spacing(nodes, ways)
    saved = [link["length_m"] for link in json.loads((DATA / "network.json").read_text())["links"]]
    print("Signal spacing (m):", lengths, "matches data/network.json" if lengths == saved else f"!= {saved}")
    for row in lane_table(nodes, ways, lengths):
        print("{:3s} {:5d} to {:5d} m  {} lanes  {}".format(*row))


if __name__ == "__main__":
    main()
