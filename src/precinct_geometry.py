"""Own ray-casting implementation for NYC filtering; coordinates are longitude, latitude.

Supports Polygon/MultiPolygon and holes. A latitude index reduces edge scans without
changing geometry. Boundary points count as inside. No GIS library performs the test.
Member 2 can reuse this implementation or use the agreed boundary data in geo.py.
"""
import math

BINS = 64
EPS = 1e-10


def prepare_ring(points):
    points = [(float(p[0]), float(p[1])) for p in points]
    if points[0] != points[-1]:
        points.append(points[0])
    box = (min(x for x, y in points), min(y for x, y in points),
           max(x for x, y in points), max(y for x, y in points))
    height = box[3] - box[1]
    buckets = [[] for _ in range(BINS)]
    for a, b in zip(points, points[1:]):
        lo, hi = sorted((a[1], b[1]))
        first = max(0, min(BINS - 1, int((lo - box[1]) / height * BINS))) if height else 0
        last = max(0, min(BINS - 1, int((hi - box[1]) / height * BINS))) if height else BINS - 1
        for i in range(first, last + 1):
            buckets[i].append((a, b))
    return box, buckets


def in_box(x, y, box):
    return box[0] - EPS <= x <= box[2] + EPS and box[1] - EPS <= y <= box[3] + EPS


def ring_location(x, y, ring):
    """Return 0 outside, 1 inside, 2 on an edge."""
    box, buckets = ring
    if not in_box(x, y, box):
        return 0
    height = box[3] - box[1]
    i = max(0, min(BINS - 1, int((y - box[1]) / height * BINS))) if height else 0
    inside = False
    for (ax, ay), (bx, by) in buckets[i]:
        cross = (x - ax) * (by - ay) - (y - ay) * (bx - ax)
        length = math.hypot(bx - ax, by - ay)
        if abs(cross) <= EPS * max(length, EPS) and min(ax, bx) - EPS <= x <= max(ax, bx) + EPS and min(ay, by) - EPS <= y <= max(ay, by) + EPS:
            return 2
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return int(inside)


def contains(x, y, polygon):
    outer = ring_location(x, y, polygon[0])
    if not outer:
        return False
    if outer == 2:
        return True
    for hole in polygon[1:]:
        location = ring_location(x, y, hole)
        if location == 2:
            return True
        if location == 1:
            return False
    return True


def prepare_precincts(geojson):
    prepared = {}
    for feature in geojson["features"]:
        area = str(int(feature["properties"]["precinct"]))
        geometry = feature["geometry"]
        if geometry["type"] == "Polygon":
            polygons = [geometry["coordinates"]]
        elif geometry["type"] == "MultiPolygon":
            polygons = geometry["coordinates"]
        else:
            raise ValueError(f"Unsupported precinct geometry: {geometry['type']}")
        prepared.setdefault(area, []).extend([[prepare_ring(ring) for ring in polygon] for polygon in polygons])
    return prepared


def locate_precinct(x, y, reported_area, precincts):
    if x is None or y is None or not math.isfinite(x) or not math.isfinite(y):
        return None
    if reported_area in precincts:
        if any(contains(x, y, p) for p in precincts[reported_area]):
            return reported_area
    for area in sorted(precincts, key=int):
        if area != reported_area and any(contains(x, y, p) for p in precincts[area]):
            return area
    return None

