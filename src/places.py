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


def task4_hotels(check_in, nights, guests, allow_live=False, with_status=False):
    """The Task 4 hotel inventory for these dates: every listed hotel inside an
    NYC precinct, once each, with its cheapest booking-site nightly rate for
    the exact dates/guests (None when no site has a price).
    with_status=True also returns the price retrieval status for the UI."""
    import hotels as H  # imported here so places.py works without Xotelo files
    priced, st = H.get_priced_hotels(check_in, nights, guests, allow_live=allow_live)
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
    if not with_status:
        return out
    got = sorted(st.get("retrieved") or [])
    status = {"price_source": "saved Xotelo prices (cache)" if not allow_live else "Xotelo (live + cache)",
              "live_calls": st.get("live_calls", 0),
              "oldest_price_retrieved_utc": got[0] if got else None,
              "newest_price_retrieved_utc": got[-1] if got else None,
              "oldest_cache_age": H.age_text(got[0]) if got else None}
    return out, status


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


# ---------------------------------------------------------------------------
# Task 8 step 3: attraction score and top 10
# ---------------------------------------------------------------------------
# Agreed rule (report): three equal parts, each scaled to 0..1.
#   wiki   1 if the attraction has a wikipedia or wikidata tag, else 0
#   hotels hotels_within_1km / the largest hotels_within_1km of any attraction
#   price  (most expensive - cheapest nearby nightly) / (most expensive - cheapest),
#          over attractions that have a priced hotel within 1 km; 0 when none
#   score = (wiki + hotels + price) / 3
# Ties: more hotels, then wiki tag, then name, then OSM id (stable order).
# None of the parts depends on the month; the month's incidents are shown as
# context and drive the precinct ranking instead.
SCORE_WEIGHTS = {"wiki": 1 / 3, "hotels": 1 / 3, "price": 1 / 3}


def month_incidents(month):
    """Member 1's per-precinct average reported incidents for the month.

    Returns ({area_id: avg_incidents}, top_five_total_area_ids, warnings).
    Uses get_outlook(month, include_summary=False): saved Task 1 table, no LLM call."""
    import sys
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)  # src.outlook imports src.config
    from src.outlook import get_outlook  # Member 1 (Tasks 1, 2, 6)
    out = get_outlook(int(month), include_summary=False)
    by_area = {geo.normalize_area_id(r["area_id"]): r["avg_incidents"] for r in out["rows"]}
    return by_area, list(out["top_five_total_area_ids"]), list(out.get("data_quality_warnings") or [])


def add_incidents(rows, incidents_by_area, warnings=()):
    """Adds area_avg_incidents (selected month, rounded to 1 decimal) to each row.
    Precinct 116 rows also get Member 1's data-quality warning."""
    note = next((w for w in warnings if "116" in w), "")
    out = []
    for r in rows:
        v = incidents_by_area.get(r["area_id"])
        out.append({**r, "area_avg_incidents": round(v, 1) if v is not None else "",
                    "incident_warning": note if r["area_id"] == "116" else ""})
    return out


def _price(r):
    v = r.get("cheapest_hotel_nightly")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def score_attractions(rows):
    """Adds score_wiki, score_hotels, score_price and score (0..1) to each row."""
    max_hotels = max((r["hotels_within_1km"] for r in rows), default=0)
    prices = [p for p in (_price(r) for r in rows) if p is not None]
    lo, hi = (min(prices), max(prices)) if prices else (None, None)
    out = []
    for r in rows:
        wiki = 1.0 if r["has_wiki"] else 0.0
        hotels = r["hotels_within_1km"] / max_hotels if max_hotels else 0.0
        p = _price(r)
        if p is None:
            price = 0.0
        elif hi == lo:
            price = 1.0
        else:
            price = (hi - p) / (hi - lo)
        score = (SCORE_WEIGHTS["wiki"] * wiki + SCORE_WEIGHTS["hotels"] * hotels
                 + SCORE_WEIGHTS["price"] * price)
        out.append({**r, "score_wiki": round(wiki, 4), "score_hotels": round(hotels, 4),
                    "score_price": round(price, 4), "score": round(score, 4)})
    return out


def rank_attractions(rows, top=10):
    """Highest score first; ties as documented above."""
    return sorted(rows, key=lambda r: (-r["score"], -r["hotels_within_1km"], not r["has_wiki"],
                                       r["name"], r["osm_id"]))[:top]


# ---------------------------------------------------------------------------
# Task 8 step 4: precinct (neighbourhood) table and top 5
# ---------------------------------------------------------------------------
# Agreed rule (report): each part scaled to 0..1, then weighted.
#   attractions 40%  n_attractions / the largest n_attractions of any precinct
#   hotels      30%  hotels_within_budget / the largest hotels_within_budget
#   incidents   30%  (most - this precinct's avg incidents) / (most - fewest)
# Median nightly price is shown but not scored. A precinct with no hotel
# within budget gets 0 hotels, a blank median and a note.
# Ties: fewer incidents, then the lower precinct number.
AREA_WEIGHTS = {"attractions": 0.4, "hotels": 0.3, "incidents": 0.3}
NO_BUDGET_NOTE = "no hotel within budget"


def _median(values):
    v = sorted(values)
    n = len(v)
    if not n:
        return None
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def area_table(attractions, hotels, incidents_by_area, budget, warnings=()):
    """One row per precinct in incidents_by_area (Member 1's 78 precincts).

    attractions: rows with area_id. hotels: task4_hotels() rows (each hotel once,
    'nightly' = its cheapest booking site, None when unpriced)."""
    n_att, wiki_att, in_budget = {}, {}, {}
    for a in attractions:
        n_att[a["area_id"]] = n_att.get(a["area_id"], 0) + 1
        if a["has_wiki"]:
            wiki_att[a["area_id"]] = wiki_att.get(a["area_id"], 0) + 1
    for h in hotels:
        if h["nightly"] is not None and h["nightly"] <= budget and h["area_id"] is not None:
            in_budget.setdefault(h["area_id"], []).append(h["nightly"])
    ids = sorted(incidents_by_area, key=int)
    max_att = max((n_att.get(a, 0) for a in ids), default=0)
    max_hot = max((len(in_budget.get(a, [])) for a in ids), default=0)
    inc = [incidents_by_area[a] for a in ids]
    lo, hi = (min(inc), max(inc)) if inc else (0, 0)
    note116 = next((w for w in warnings if "116" in w), "")
    rows = []
    for a in ids:
        prices = in_budget.get(a, [])
        s_att = n_att.get(a, 0) / max_att if max_att else 0.0
        s_hot = len(prices) / max_hot if max_hot else 0.0
        s_inc = (hi - incidents_by_area[a]) / (hi - lo) if hi != lo else 1.0
        med = _median(prices)
        rows.append({
            "area_id": a, "neighbourhood": f"Precinct {a}",
            "n_attractions": n_att.get(a, 0), "n_attractions_with_wiki": wiki_att.get(a, 0),
            "avg_incidents": round(incidents_by_area[a], 1),
            "hotels_within_budget": len(prices),
            "median_nightly_within_budget": round(med, 2) if med is not None else "",
            "budget_per_night": budget,
            "note": "" if prices else NO_BUDGET_NOTE,
            "incident_warning": note116 if a == "116" else "",
            "score_attractions": round(s_att, 4), "score_hotels": round(s_hot, 4),
            "score_incidents": round(s_inc, 4),
            "score": round(AREA_WEIGHTS["attractions"] * s_att + AREA_WEIGHTS["hotels"] * s_hot
                           + AREA_WEIGHTS["incidents"] * s_inc, 4),
            "_inc": incidents_by_area[a],
        })
    return rows


def rank_areas(rows, top=5):
    ranked = sorted(rows, key=lambda r: (-r["score"], r["_inc"], int(r["area_id"])))
    return [{k: v for k, v in r.items() if k != "_inc"} for r in ranked[:top]]


# ---------------------------------------------------------------------------
# Task 8 step 5: get_places (app + assistant) and build_places (CSV outputs)
# ---------------------------------------------------------------------------
SOURCES_T8 = [
    SOURCE,
    "Hotels and prices: Xotelo API (data.xotelo.com), saved replies for the searched dates",
    "Reported incidents: NYPD Complaint Data (qgea-i56i) 2022-2024, via Member 1's get_outlook",
    "Precinct boundaries: NYC Open Data, Police Precincts (y76i-bdw7)",
]
ATTRACTION_COLS = ["rank", "name", "category", "area_id", "neighbourhood", "has_wiki",
                   "hotels_within_1km", "affordable_within_1km", "cheapest_hotel_name",
                   "cheapest_hotel_nightly", "cheapest_hotel_provider", "area_avg_incidents",
                   "score_wiki", "score_hotels", "score_price", "score", "incident_warning",
                   "lat", "lon", "osm_id", "osm_url"]
AREA_COLS = ["rank", "area_id", "neighbourhood", "n_attractions", "n_attractions_with_wiki",
             "avg_incidents", "hotels_within_budget", "median_nightly_within_budget",
             "budget_per_night", "score_attractions", "score_hotels", "score_incidents",
             "score", "note", "incident_warning"]
_HOTEL_CTX = {}  # (check_in, nights, guests, budget) -> (rows, hotels, status)


def _hotel_context(attractions, check_in, nights, guests, budget):
    """Hotels within 1 km of every attraction; reused for repeated requests."""
    key = (str(check_in), int(nights), int(guests), float(budget), len(attractions))
    if key not in _HOTEL_CTX:
        hotels, status = task4_hotels(check_in, nights, guests, with_status=True)
        _HOTEL_CTX[key] = (add_hotel_context(attractions, hotels, budget), hotels, status)
    return _HOTEL_CTX[key]


def _pick(row, cols, rank):
    return {c: (rank if c == "rank" else row.get(c, "")) for c in cols}


def build_places(month, check_in, nights, guests, budget):
    """Everything for Task 8: ALL attractions and ALL precincts, ranked."""
    month, nights, guests, budget = int(month), int(nights), int(guests), float(budget)
    if not 1 <= month <= 12 or nights < 1 or guests < 1 or budget <= 0:
        raise ValueError("month 1-12, nights >= 1, guests >= 1 and budget > 0 are required")
    attractions, att_stats, att_meta = load_attractions(allow_live=False)
    if not attractions:
        raise RuntimeError(att_stats.get("error", "No attractions available"))
    with_hotels, hotels, price_status = _hotel_context(attractions, check_in, nights, guests, budget)
    incidents, top5_total, warnings = month_incidents(month)
    scored = score_attractions(add_incidents(with_hotels, incidents, warnings))
    all_attr = [_pick(r, ATTRACTION_COLS, i)
                for i, r in enumerate(rank_attractions(scored, top=len(scored)), 1)]
    areas = rank_areas(area_table(attractions, hotels, incidents, budget, warnings), top=len(incidents))
    all_areas = [_pick(r, AREA_COLS, i) for i, r in enumerate(areas, 1)]
    in_budget = [h for h in hotels if h["nightly"] is not None and h["nightly"] <= budget]
    request = {"month": month, "check_in": str(check_in), "nights": nights, "guests": guests,
               "budget_per_night": budget, "currency": "USD"}
    evidence = {**request,
                "attractions_in_nyc": len(attractions),
                "attractions_with_wiki": sum(1 for a in attractions if a["has_wiki"]),
                "hotels_in_nyc": len(hotels),
                "hotels_priced_for_dates": sum(1 for h in hotels if h["nightly"] is not None),
                "hotels_within_budget": len(in_budget),
                "precincts": len(incidents),
                "precincts_with_no_hotel_within_budget": sum(1 for r in all_areas if r["note"]),
                "attraction_score": "1/3 wiki tag + 1/3 hotels within 1 km + 1/3 cheapest nearby price",
                "precinct_score": "40% attractions + 30% hotels within budget + 30% fewer incidents"}
    return {"request": request, "all_attractions": all_attr, "all_neighbourhoods": all_areas,
            "in_budget_hotels": in_budget, "summary_evidence": evidence,
            "attractions_retrieved_utc": att_meta["retrieved_utc"], "price_status": price_status,
            "data_quality_warnings": warnings}


# ---------------------------------------------------------------------------
# Task 8 step 6: grounded LLM summary, checked by Member 3's number checker
# ---------------------------------------------------------------------------
SUMMARY_SYSTEM = (
    "You write a short traveler-friendly summary of New York places to visit and "
    "precincts to stay in, using ONLY the JSON evidence you are given.\n"
    "Rules:\n"
    "- About 150 words of plain prose. No tables, no markdown headings.\n"
    "- Every number must be copied exactly from the evidence, written in digits, and "
    "placed right after the attraction or precinct it belongs to. Never compute, round "
    "differently, add or compare numbers.\n"
    "- Name areas as 'Precinct <area_id>'.\n"
    "- Mention a few top attractions and the top precincts with their hotels within "
    "budget and median nightly price in USD.\n"
    "- Say 'reported incidents'. Never call an area or place safe, unsafe, dangerous or "
    "crime-ridden, and do not judge the people who live there.\n"
    "- If a row has an incident_warning, mention it briefly.\n"
    "- End with one sentence WITHOUT numbers saying that reported incident counts do "
    "not measure personal risk.")
BANNED_WORDS = ("safe", "safest", "safer", "unsafe", "dangerous", "crime-ridden")
SUMMARY_ATTR_KEYS = ["rank", "name", "category", "area_id", "has_wiki", "hotels_within_1km",
                     "affordable_within_1km", "cheapest_hotel_name", "cheapest_hotel_nightly",
                     "area_avg_incidents", "incident_warning"]
SUMMARY_AREA_KEYS = ["rank", "area_id", "n_attractions", "avg_incidents", "hotels_within_budget",
                     "median_nightly_within_budget", "note", "incident_warning"]


def _banned(text):
    import re
    return [w for w in BANNED_WORDS if re.search(r"\b" + re.escape(w) + r"\b", text, re.I)]


def summarize_places(result, llm=None, max_attempts=3):
    """Ask the main LLM for a short summary of the top 10 / top 5 and keep it
    only if Member 3's number checker (and a wording check) passes.

    llm(system, user) -> {"text", "model", "source", ...}; defaults to
    llm_client.chat (Groq openai/gpt-oss-120b, temperature 0, cached).
    Returns {"summary", "summary_status" ("verified" / "table_only"), "reason",
    "attempts", "checks", "model", "llm_sources", "system_prompt", "user_prompt"}."""
    import json as _json
    import number_check
    if llm is None:
        import llm_client
        llm = llm_client.chat
    attrs = [{k: r.get(k, "") for k in SUMMARY_ATTR_KEYS} for r in result["top_attractions"]]
    areas = [{k: r.get(k, "") for k in SUMMARY_AREA_KEYS} for r in result["top_neighbourhoods"]]
    for a in areas:
        a["name"] = f"Precinct {a['area_id']}"
    facts = {k: v for k, v in result["summary_evidence"].items()
             if k in ("month", "check_in", "nights", "guests", "budget_per_night", "currency")}
    user = ("Evidence (JSON):\n" + _json.dumps(
        {"request": facts, "top_10_attractions": attrs, "top_5_precincts": areas},
        ensure_ascii=False, indent=1) + "\nWrite the summary now.")
    rows = attrs + areas
    out = {"summary": None, "summary_status": "table_only", "reason": None, "attempts": 0,
           "checks": [], "model": None, "llm_sources": [], "system_prompt": SUMMARY_SYSTEM,
           "user_prompt": user}
    feedback = ""
    for attempt in range(1, max_attempts + 1):
        try:
            reply = llm(SUMMARY_SYSTEM, user + feedback)
        except Exception as e:  # no key, API down and nothing cached
            out.update(attempts=attempt, reason=f"LLM unavailable: {e}")
            return out
        text = (reply.get("text") or "").strip()
        out["model"] = reply.get("model")
        out["llm_sources"].append(reply.get("source"))
        res = number_check.check(text, rows, facts)
        bad = _banned(text)
        ok = res["ok"] and not bad
        out["checks"].append({"attempt": attempt, **res, "banned_words": bad})
        out["attempts"] = attempt
        if ok:
            out.update(summary=text, summary_status="verified", reason=None)
            return out
        why = number_check.explain(res) if not res["ok"] else ""
        if bad:
            why = (why + "; " if why else "") + "banned wording: " + ", ".join(bad)
        out["reason"] = why
        feedback = number_check.RETRY_NOTE.format(why=why) + (
            " Do not use the words safe, unsafe or dangerous." if bad else "")
    return out


def get_places(month, check_in, nights, guests, budget, include_summary=False):
    """Task 8 for the app and assistant: top 10 attractions, top 5 precincts,
    map points, evidence, sources and data status (saved data only).
    include_summary=True adds a number-checked LLM summary ("summary" is None
    unless it passed)."""
    full = build_places(month, check_in, nights, guests, budget)
    top_attr = full["all_attractions"][:10]
    top_areas = full["all_neighbourhoods"][:5]
    res = {
        "top_attractions": top_attr,
        "top_neighbourhoods": top_areas,
        "summary_evidence": full["summary_evidence"],
        "sources": SOURCES_T8,
        "data_status": {**full["price_status"],
                        "attractions_retrieved_utc": full["attractions_retrieved_utc"]},
        "data_quality_warnings": full["data_quality_warnings"],
        "map_points": {
            "attractions": [{k: r[k] for k in ("name", "category", "neighbourhood", "lat", "lon", "rank")}
                            for r in top_attr],
            "hotels": [{"name": h["name"], "lat": h["lat"], "lon": h["lon"],
                        "nightly_price": h["nightly"], "area_id": h["area_id"]}
                       for h in full["in_budget_hotels"]],
        },
    }
    if include_summary:
        res["llm_summary"] = summarize_places(res)
        res["summary"] = res["llm_summary"]["summary"]
        res["summary_status"] = res["llm_summary"]["summary_status"]
    return res
