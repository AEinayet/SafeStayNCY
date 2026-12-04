"""SafeStay geography helpers (Member 2).

Coordinates: GeoJSON rings store (lon, lat). Function arguments are always
explicitly (lat, lon).
Edge rule: a point exactly on a boundary gets whatever the strict ">"
comparisons decide (deterministic); if several precincts match, the first wins.
Unmatched / missing coordinates -> None (unknown area, never treated as safe).
"""

from math import radians, sin, cos, asin, sqrt

EARTH_RADIUS_KM = 6371.0


def point_in_ring(lat, lon, ring):
    """Ray casting on one ring of (lon, lat) corners."""
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if (y1 > lat) != (y2 > lat):  # edge straddles the point's latitude
            x_cross = x1 + (lat - y1) * (x2 - x1) / (y2 - y1)
            if x_cross > lon:  # crossing lies to the right (east)
                inside = not inside
    return inside


def point_in_polygon(lat, lon, polygon):
    """polygon = [outer_ring, hole1, ...]; holes flip the result back."""
    inside = False
    for ring in polygon:
        if point_in_ring(lat, lon, ring):
            inside = not inside
    return inside


def point_in_multipolygon(lat, lon, geometry):
    if geometry["type"] == "Polygon":
        parts = [geometry["coordinates"]]
    elif geometry["type"] == "MultiPolygon":
        parts = geometry["coordinates"]
    else:
        raise ValueError(f"Unsupported geometry: {geometry['type']}")
    return any(point_in_polygon(lat, lon, p) for p in parts)


def find_area(lat, lon, precincts):
    """precincts = list of (area_id, geometry). Returns area_id or None."""
    if lat is None or lon is None:
        return None
    for area_id, geom in precincts:
        if point_in_multipolygon(lat, lon, geom):
            return area_id
    return None


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometers between (lat1, lon1) and (lat2, lon2)."""
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(min(1.0, a)))


# ---------------------------------------------------------------------------
# Precinct boundaries (NYC Open Data y76i-bdw7)
# ---------------------------------------------------------------------------
import json

PRECINCT_SOURCE = "https://data.cityofnewyork.us/Public-Safety/Police-Precincts/y76i-bdw7"


def normalize_area_id(value):
    """'1', ' 1', 1, 1.0, '1.0' -> '1'. Shared rule with Member 1 (addr_pct_cd)."""
    if value is None:
        return None
    s = str(value).strip()
    if s == "" or s.lower() == "nan":
        return None
    if s.endswith(".0"):
        s = s[:-2]
    return str(int(s))


def load_precincts(path):
    """Return list of (area_id, geometry) from a precinct GeoJSON (raw or processed)."""
    with open(path) as f:
        data = json.load(f)
    out = []
    for feat in data["features"]:
        props = feat["properties"]
        raw = props.get("area_id", props.get("precinct"))
        out.append((normalize_area_id(raw), feat["geometry"]))
    return out


def write_processed_precincts(raw_path, out_path, retrieved):
    feats = []
    for area_id, geom in load_precincts(raw_path):
        feats.append({"type": "Feature",
                      "properties": {"area_id": area_id,
                                     "display_name": f"Precinct {area_id}"},
                      "geometry": geom})
    feats.sort(key=lambda f: int(f["properties"]["area_id"]))
    with open(out_path, "w") as f:
        json.dump({"type": "FeatureCollection",
                   "metadata": {"source": PRECINCT_SOURCE, "retrieved": retrieved,
                                "id_field": "precinct -> area_id (normalized string)",
                                "coordinate_order": "[lon, lat]"},
                   "features": feats}, f)
    return len(feats)
