"""SafeStay attractions (Member 2, Task 8) - step 1: collect and place.

What this file does now:
  1. Sends ONE compact Overpass query for named attractions in a box around
     NYC (museums, galleries, viewpoints, zoos, aquariums, theme parks,
     tourism=attraction, named parks). "out tags center" gives every way or
     relation a single centre point and leaves out the long node lists.
  2. Caches the reply with its request (endpoint, query, User-Agent) and
     retrieval time. Later runs read the cache and never call Overpass again.
  3. Keeps each OSM object once (OSM identity = type + id, e.g. "way/123").
     Then merges the same place mapped twice by different OSM objects
     (same name, same precinct, within 200 m; see merge_same_place).
  4. Puts each one in a police precinct with our own ray casting
     (geo.find_area). The box also covers bits of New Jersey, Westchester and
     Nassau; those points match no precinct and are dropped (counted).
  5. Records has_wiki = the object has a wikipedia OR wikidata tag.

We keep EVERY named attraction inside a precinct (not just 30). Note for the
ranking step: thousands of small named parks (playgrounds, triangles, malls)
come along, so the score should lean on has_wiki and category, not raw counts.

Data (c) OpenStreetMap contributors, ODbL. Credit OSM in the app and report.
"""

import csv
import json
import os
import ssl
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone

import geo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, "data", "cache", "overpass")
CACHE_FILE = os.path.join(CACHE_DIR, "attractions_nyc.json")
PRECINCTS_PATH = os.path.join(ROOT, "data", "processed", "precincts.geojson")
ATTRACTIONS_CSV = os.path.join(ROOT, "data", "processed", "attractions.csv")

ENDPOINT = "https://overpass-api.de/api/interpreter"  # Appendix A
UA = "SafeStay-CS4371-student-project/1.0 (NYC attractions, one cached query)"
MIN_GAP_S = 1.1  # >= 1 s between calls to Overpass
# south, west, north, east: the precinct boundaries' extent, rounded outward
BBOX = (40.49, -74.26, 40.92, -73.69)

TOURISM_TYPES = ["museum", "gallery", "viewpoint", "zoo", "aquarium",
                 "theme_park", "attraction"]

QUERY = (
    "[out:json][timeout:180];\n"
    "(\n"
    f'  nwr["tourism"~"^({"|".join(TOURISM_TYPES)})$"]["name"]({",".join(map(str, BBOX))});\n'
    f'  nwr["leisure"="park"]["name"]({",".join(map(str, BBOX))});\n'
    ");\n"
    "out tags center;"
)

# When an object has several tags, its category is the first match here
# (e.g. a zoo that is also tagged tourism=attraction counts as "zoo").
CATEGORY_ORDER = ["zoo", "aquarium", "theme_park", "museum", "gallery",
                  "viewpoint", "attraction", "park"]

SOURCE = ("Attractions: OpenStreetMap via the Overpass API "
          "(data (c) OpenStreetMap contributors, ODbL)")

try:  # macOS python.org builds lack system CA certs; certifi supplies them
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _SSL = ssl.create_default_context()

_last_call = [0.0]


# ---------------------------------------------------------------------------
# Cache + live API
# ---------------------------------------------------------------------------
def _http_post_json(url, query):
    """One HTTP POST to Overpass (tests replace this function)."""
    body = urllib.parse.urlencode({"data": query}).encode()
    req = urllib.request.Request(url, data=body, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=200, context=_SSL) as r:
        return json.load(r)


def fetch_attractions(allow_live=True, cache_file=CACHE_FILE):
    """Return the cache record {endpoint, query, user_agent, bbox,
    retrieved_utc, response, source}. source is "cache" or "live".
    Returns None when nothing is cached and live calls are not allowed."""
    if os.path.exists(cache_file):
        with open(cache_file) as f:
            rec = json.load(f)
        rec["source"] = "cache"
        return rec
    if not allow_live:
        return None
    wait = MIN_GAP_S - (time.time() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.time()
    body = _http_post_json(ENDPOINT, QUERY)
    if not isinstance(body, dict) or "elements" not in body:
        raise RuntimeError("Overpass reply has no 'elements'")
    rec = {"endpoint": ENDPOINT, "method": "POST", "query": QUERY,
           "user_agent": UA, "bbox_s_w_n_e": list(BBOX),
           "retrieved_utc": datetime.now(timezone.utc).isoformat(),
           "response": body}
    os.makedirs(os.path.dirname(cache_file), exist_ok=True)
    with open(cache_file, "w") as f:
        json.dump(rec, f)
    rec["source"] = "live"
    return rec


# ---------------------------------------------------------------------------
# Parse, deduplicate, place in precincts
# ---------------------------------------------------------------------------
def category(tags):
    found = set()
    if tags.get("tourism") in TOURISM_TYPES:
        found.add(tags["tourism"])
    if tags.get("leisure") == "park":
        found.add("park")
    for c in CATEGORY_ORDER:
        if c in found:
            return c
    return None


def _coords(el):
    """(lat, lon): nodes have lat/lon, ways/relations have a 'center'."""
    if "lat" in el and "lon" in el:
        return el["lat"], el["lon"]
    c = el.get("center") or {}
    return c.get("lat"), c.get("lon")


def build_attractions(rec, precincts):
    """Turn an Overpass record into attraction rows.

    Returns (rows, stats). rows keep only named attractions with coordinates
    inside an NYC precinct; stats counts everything dropped and why."""
    stats = Counter()
    rows, seen = [], set()
    for el in rec["response"]["elements"]:
        stats["returned"] += 1
        osm_id = f"{el.get('type')}/{el.get('id')}"
        if osm_id in seen:
            stats["dropped_duplicate_osm_id"] += 1
            continue
        seen.add(osm_id)
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        cat = category(tags)
        lat, lon = _coords(el)
        if not name or cat is None:
            stats["dropped_no_name_or_type"] += 1
            continue
        if lat is None or lon is None:
            stats["dropped_no_coordinates"] += 1
            continue
        area = geo.find_area(lat, lon, precincts)
        if area is None:
            stats["dropped_outside_nyc"] += 1
            continue
        rows.append({
            "osm_id": osm_id, "name": name, "category": cat,
            "lat": round(lat, 7), "lon": round(lon, 7),
            "area_id": area, "neighbourhood": f"Precinct {area}",
            "has_wiki": bool(tags.get("wikipedia") or tags.get("wikidata")),
            "wikipedia": tags.get("wikipedia", ""),
            "wikidata": tags.get("wikidata", ""),
            "osm_url": f"https://www.openstreetmap.org/{osm_id}",
            "retrieved_utc": rec["retrieved_utc"],
        })
    stats["kept"] = len(rows)
    rows.sort(key=lambda r: (r["category"], r["name"], r["osm_id"]))
    return rows, dict(stats)


MERGE_KM = 0.2  # same name + same precinct + within 200 m = same place
_KIND_RANK = {"relation": 0, "way": 1, "node": 2}  # outlines beat single points
# Big areas: a park's pin and the centre of its outline can be 1-2 km apart.
# So for parks/attractions mapped with an outline, the same name in the same
# precinct is one place whatever the distance (the precinct limits the area).
AREA_CATEGORIES = {"park", "attraction"}
# Labels that name a programme or a kind of spot, not one place. Checked by
# hand: "Greenstreets" (NYC Parks planted traffic islands) tags many separate
# little plots, so they are never merged by the big-area rule.
GENERIC_NAMES = {"greenstreets"}


def normalize_name(name):
    """'Saint Patrick’s  Cathedral' -> "saint patrick's cathedral"."""
    s = name.replace("\u2019", "'").replace("\u2018", "'").lower()
    return " ".join(s.split())


def _keeper_order(r):
    """Which entry survives a merge: wiki tag first, then relation/way over
    node, then the smallest OSM number (so the result never depends on order)."""
    kind, num = r["osm_id"].split("/")
    return (not r["has_wiki"], _KIND_RANK.get(kind, 3), int(num))


def merge_same_place(rows, max_km=MERGE_KM):
    """OSM often maps one place twice (e.g. a point for the museum and an
    outline for its building). Entries with the same normalized name in the
    same precinct that are within max_km of each other (directly or through a
    chain of such entries) become ONE row. Parks/attractions with an outline
    (a way or relation) are big areas: there the same name in the same
    precinct is merged at any distance, except GENERIC_NAMES. Same-name
    places farther apart otherwise stay separate (e.g. one gallery's two
    Chelsea addresses). Returns (rows, merged_away_count)."""
    groups = {}
    for r in rows:
        groups.setdefault((normalize_name(r["name"]), r["area_id"]), []).append(r)
    out, merged = [], 0
    for members in groups.values():
        parent = list(range(len(members)))  # union-find over close pairs

        def root(i):
            while parent[i] != i:
                i = parent[i]
            return i
        name = normalize_name(members[0]["name"])
        big_area = (name not in GENERIC_NAMES
                    and all(r["category"] in AREA_CATEGORIES for r in members)
                    and any(not r["osm_id"].startswith("node/") for r in members))
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                a, b = members[i], members[j]
                if big_area or geo.haversine_km(a["lat"], a["lon"], b["lat"], b["lon"]) <= max_km:
                    parent[root(j)] = root(i)
        clusters = {}
        for i, r in enumerate(members):
            clusters.setdefault(root(i), []).append(r)
        for cl in clusters.values():
            cl.sort(key=_keeper_order)
            keep = dict(cl[0])
            keep["has_wiki"] = any(r["has_wiki"] for r in cl)
            keep["merged_osm_ids"] = ";".join(r["osm_id"] for r in cl[1:])
            merged += len(cl) - 1
            out.append(keep)
    out.sort(key=lambda r: (r["category"], r["name"], r["osm_id"]))
    return out, merged


def load_attractions(allow_live=True):
    """All named NYC attractions with their precinct, plus stats and source."""
    rec = fetch_attractions(allow_live)
    if rec is None:
        return [], {"error": "No cached Overpass reply and live calls are off."}, None
    rows, stats = build_attractions(rec, geo.load_precincts(PRECINCTS_PATH))
    rows, stats["merged_same_place"] = merge_same_place(rows)
    stats["kept"] = len(rows)
    meta = {"source": SOURCE, "endpoint": rec["endpoint"],
            "retrieved_utc": rec["retrieved_utc"], "cache_status": rec["source"]}
    return rows, stats, meta


def summary(rows, stats):
    """Counts for the report: by category, wiki tags, precincts, drops."""
    by_cat = Counter(r["category"] for r in rows)
    wiki_by_cat = Counter(r["category"] for r in rows if r["has_wiki"])
    return {
        "stats": stats,
        "by_category": {c: by_cat.get(c, 0) for c in CATEGORY_ORDER},
        "with_wiki_by_category": {c: wiki_by_cat.get(c, 0) for c in CATEGORY_ORDER},
        "with_wiki_total": sum(wiki_by_cat.values()),
        "precincts_with_attractions": len({r["area_id"] for r in rows}),
    }


def save_csv(rows, path=ATTRACTIONS_CSV):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cols = ["osm_id", "name", "category", "lat", "lon", "area_id",
            "neighbourhood", "has_wiki", "wikipedia", "wikidata", "merged_osm_ids", "osm_url",
            "retrieved_utc"]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return path


# ---------------------------------------------------------------------------
# Task 8 step 2: hotels within 1 km of each attraction
# ---------------------------------------------------------------------------
HOTEL_RADIUS_KM = 1.0
DEFAULT_BUDGET = 250.0   # USD per night before taxes, same meaning as Task 4
_DEG_LAT_KM = 111.0      # 1 degree of latitude ~ 111 km (used only to skip far hotels fast)


def task4_hotels(check_in, nights, guests, allow_live=False):
    """The Task 4 hotel inventory for these dates: every listed hotel inside an
    NYC precinct, once each, with its cheapest booking-site nightly rate for
    the exact dates/guests (None when no site has a price)."""
    import hotels as H  # imported here so places.py works without Xotelo files
    priced, _ = H.get_priced_hotels(check_in, nights, guests, allow_live=allow_live)
    out = []
    for h in priced.values():
        if h["area_id"] is None or h["lat"] is None or h["lon"] is None:
            continue
        p = h.get("price")
        out.append({"hotel_id": h["hotel_id"], "name": h["name"],
                    "lat": float(h["lat"]), "lon": float(h["lon"]),
                    "area_id": h["area_id"],
                    "nightly": p["nightly"] if p else None,
                    "provider": p["cheapest_provider"] if p else None})
    return out


def add_hotel_context(attractions, hotels, budget=DEFAULT_BUDGET, radius_km=HOTEL_RADIUS_KM):
    """Adds to every attraction (with our own haversine):
      hotels_within_1km      ALL distinct Task 4 hotels within radius (priced or not)
      priced_within_1km      those with a price for the dates
      affordable_within_1km  those whose cheapest nightly rate <= budget (separate count)
      cheapest_hotel_*       cheapest priced hotel within radius (blank if none)
    A hotel is counted once, never once per booking site. Returns new rows."""
    lat_pad = radius_km / _DEG_LAT_KM * 1.05
    by_lat = sorted(hotels, key=lambda h: h["lat"])
    lats = [h["lat"] for h in by_lat]
    import bisect
    out = []
    for a in attractions:
        lo = bisect.bisect_left(lats, a["lat"] - lat_pad)
        hi = bisect.bisect_right(lats, a["lat"] + lat_pad)
        near = [h for h in by_lat[lo:hi]
                if geo.haversine_km(a["lat"], a["lon"], h["lat"], h["lon"]) <= radius_km]
        priced = [h for h in near if h["nightly"] is not None]
        cheapest = min(priced, key=lambda h: (h["nightly"], h["name"] or "", h["hotel_id"]),
                       default=None)
        row = dict(a)
        row.update({
            "hotels_within_1km": len(near),
            "priced_within_1km": len(priced),
            "affordable_within_1km": sum(1 for h in priced if h["nightly"] <= budget),
            "budget_per_night": budget,
            "cheapest_hotel_id": cheapest["hotel_id"] if cheapest else "",
            "cheapest_hotel_name": cheapest["name"] if cheapest else "",
            "cheapest_hotel_nightly": cheapest["nightly"] if cheapest else "",
            "cheapest_hotel_provider": cheapest["provider"] if cheapest else "",
        })
        out.append(row)
    return out


def rank_by_hotels(rows, top=10):
    """Most hotels within 1 km first. Ties: Wikipedia/Wikidata tag first, then
    more affordable hotels, then name and OSM id (so the order is stable)."""
    return sorted(rows, key=lambda r: (-r["hotels_within_1km"], not r["has_wiki"],
                                       -r["affordable_within_1km"], r["name"], r["osm_id"]))[:top]


HOTEL_CONTEXT_COLS = ["rank", "osm_id", "name", "category", "area_id", "neighbourhood",
                      "has_wiki", "hotels_within_1km", "priced_within_1km",
                      "affordable_within_1km", "budget_per_night", "cheapest_hotel_id",
                      "cheapest_hotel_name", "cheapest_hotel_nightly",
                      "cheapest_hotel_provider", "check_in", "nights", "guests",
                      "lat", "lon", "osm_url"]


def write_hotel_context_csv(path, rows, check_in, nights, guests):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HOTEL_CONTEXT_COLS, extrasaction="ignore")
        w.writeheader()
        for i, r in enumerate(rows, 1):
            w.writerow({**r, "rank": i, "check_in": str(check_in),
                        "nights": nights, "guests": guests})
    return path
