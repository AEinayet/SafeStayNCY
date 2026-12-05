"""SafeStay hotel search (Member 2, Task 4).

What a user sees: only "SafeStay hotels", meaning hotels that
  1. sit inside an NYC police precinct (our own ray casting in geo.py), and
  2. have a real Xotelo price for the EXACT dates and guests searched,
  3. and whose cheapest nightly rate is within the nightly budget.
Hotels that fail a rule are hidden from the user. The counts of what was
filtered out are kept in result["filter_stats"] for the report and CSVs only.

Price rules (stated in the report too):
  * Xotelo returns one nightly rate per booking site, in USD, per room, for the
    given adults. "tax" is empty in every cached reply, so prices are BEFORE
    taxes and fees. Stay total = nightly rate x nights.
  * We keep every booking site's price. A hotel's price = its cheapest site.
  * We never invent a price and never borrow one from other dates/guests:
    a hotel with no rates for the searched dates is simply not a SafeStay hotel.

Cache rules: every reply is saved with its request and retrieval time. A
search reads the cache first and only calls Xotelo for requests that are not
cached, waiting >= 1 s between calls. If Xotelo fails, the search keeps going
with cached data and reports that live prices failed plus the cache age.
"""

import csv
import glob
import json
import os
import ssl
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

import geo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, "data", "cache", "xotelo")
PRECINCTS_PATH = os.path.join(ROOT, "data", "processed", "precincts.geojson")
OUTPUTS = os.path.join(ROOT, "outputs")

BASE = "https://data.xotelo.com/api"
LOCATION_KEY = "g60763"  # New York City (Appendix A)
UA = "SafeStay-CS4371-student-project/1.0"
MIN_GAP_S = 1.1           # >= 1 s between calls to Xotelo
DEFAULT_MAX_LIVE = 30     # live rate calls per search (keeps a demo search short)
NEARBY_KM = 2.0
CURRENCY = "USD"

SOURCES = [
    "Hotel list and prices: Xotelo API (data.xotelo.com), location g60763",
    "Precinct boundaries: NYC Open Data, Police Precincts (y76i-bdw7)",
]

HOW_WE_PICK = (
    "How we pick hotels: we only show hotels that (1) are inside an NYC police "
    "precinct, (2) have a real price from a booking site for your exact dates "
    "and number of guests, and (3) cost no more than your nightly budget. "
    "A hotel's price is its cheapest booking site's nightly rate in USD, before "
    "taxes and fees; the stay total is that rate times the number of nights. "
    "We never guess a price or reuse one from other dates. Answer (a) is the "
    "cheapest such hotel. Answer (b) is the cheapest one outside the five "
    "precincts with the most reported incidents in your travel month."
)

NO_MATCH_MSG = ("No SafeStay hotels match these dates and budget. "
                "Try a higher nightly budget or different dates.")

try:  # macOS python.org builds lack system CA certs; certifi supplies them
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _SSL = ssl.create_default_context()

_last_call = [0.0]
_precincts = []


# ---------------------------------------------------------------------------
# Cache + live API
# ---------------------------------------------------------------------------
def _now():
    return datetime.now(timezone.utc)


def _http_get_json(url):
    """One HTTP GET to Xotelo (tests replace this function)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30, context=_SSL) as r:
        return json.load(r)


def _read_cache(name):
    path = os.path.join(CACHE_DIR, name)
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def fetch(endpoint, params, cache_name, allow_live=True):
    """Return a cache record {endpoint, params, url, retrieved_utc, response, source}.

    source is "cache" or "live". Returns None when not cached and live is not
    allowed. Raises if the live call fails (caller decides what to do).
    """
    rec = _read_cache(cache_name)
    if rec is not None:
        rec["source"] = "cache"
        return rec
    if not allow_live:
        return None
    wait = MIN_GAP_S - (time.time() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    url = f"{BASE}/{endpoint}?{urllib.parse.urlencode(params)}"
    _last_call[0] = time.time()
    body = _http_get_json(url)
    if not isinstance(body, dict) or body.get("error"):
        raise RuntimeError(f"Xotelo error: {(body or {}).get('error') if isinstance(body, dict) else body}")
    rec = {"endpoint": endpoint, "params": params, "url": url,
           "retrieved_utc": _now().isoformat(), "response": body}
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(os.path.join(CACHE_DIR, cache_name), "w") as f:
        json.dump(rec, f, indent=1)
    rec["source"] = "live"
    return rec


def age_text(retrieved_utc, now=None):
    """'3 h 5 min' style age of a cached reply."""
    then = datetime.fromisoformat(retrieved_utc)
    mins = int(((now or _now()) - then).total_seconds() // 60)
    days, rem = divmod(mins, 1440)
    hours, mins = divmod(rem, 60)
    if days:
        return f"{days} d {hours} h"
    if hours:
        return f"{hours} h {mins} min"
    return f"{mins} min"


# ---------------------------------------------------------------------------
# Hotel list + areas
# ---------------------------------------------------------------------------
def _get_precincts():
    if not _precincts:
        _precincts.extend(geo.load_precincts(PRECINCTS_PATH))
    return _precincts


def load_hotel_list(allow_live=True):
    """All listed NYC hotels with their precinct. Uses cached list pages first."""
    hotels, offset, pages = {}, 0, []
    while True:
        name = f"list_{LOCATION_KEY}_off{offset}_lim30.json"
        try:
            rec = fetch("list", {"location_key": LOCATION_KEY, "offset": offset,
                                 "limit": 30, "sort": "best_value"}, name, allow_live)
        except Exception:
            rec = None  # API down: keep the pages we already have
        if rec is None:
            break
        pages.append(rec)
        page = ((rec["response"] or {}).get("result") or {}).get("list") or []
        if not page:
            break
        for h in page:
            if h.get("key") and h["key"] not in hotels:
                g = h.get("geo") or {}
                lat, lon = g.get("latitude"), g.get("longitude")
                area = geo.find_area(lat, lon, _get_precincts())
                hotels[h["key"]] = {
                    "hotel_id": h["key"], "name": h.get("name"),
                    "lat": lat, "lon": lon, "area_id": area,
                    "neighbourhood": f"Precinct {area}" if area else None,
                    "rating": (h.get("review_summary") or {}).get("rating"),
                    "url": h.get("url"),
                }
        offset += 30
    return hotels, pages


# ---------------------------------------------------------------------------
# Rates
# ---------------------------------------------------------------------------
def _rates_name(hotel_id, chk_in, chk_out, guests):
    return f"rates_{hotel_id}_{chk_in}_{chk_out}_a{guests}.json"


def _price_info(rec, nights):
    """Turn a rates record into a price dict, or None when no site has a rate."""
    res = ((rec or {}).get("response") or {}).get("result") or {}
    sites = []
    for r in res.get("rates") or []:
        if isinstance(r.get("rate"), (int, float)) and r["rate"] > 0:
            sites.append({"provider": r.get("name") or r.get("code"),
                          "nightly": float(r["rate"]),
                          "tax": r.get("tax")})
    if not sites:
        return None
    sites.sort(key=lambda s: (s["nightly"], s["provider"]))
    best = sites[0]
    return {"currency": res.get("currency") or CURRENCY,
            "cheapest_provider": best["provider"],
            "nightly": best["nightly"],
            "stay_total": round(best["nightly"] * nights, 2),
            "sites": sites,
            "retrieved_utc": rec["retrieved_utc"],
            "source": rec["source"]}


def _top5_areas(month):
    """Member 1's five precincts with the most reported incidents for the month.

    Returns (area_id list, note, data-quality warnings). Uses Member 1's
    get_outlook(month, include_summary=False) from src/outlook.py, which reads
    the saved Task 1 table and makes no LLM call. Falls back to a clearly
    labelled STUB only if that module or its data cannot be loaded.
    """
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)  # src.outlook imports src.config
    try:
        from src.outlook import get_outlook  # Member 1 (Tasks 1, 2, 6)
        out = get_outlook(int(month), include_summary=False)
        raw_ids = out["top_five_total_area_ids"]
    except (ImportError, OSError, ValueError, KeyError) as e:
        return list(STUB_TOP5), ("STUB: Member 1's get_outlook(month) could not be "
                                 f"loaded ({type(e).__name__}: {e}), so these five "
                                 "precincts are a placeholder, not real results."), []
    ids = [geo.normalize_area_id(a) for a in raw_ids][:5]
    note = (f"Member 1 get_outlook({int(month)}): the five precincts with the highest "
            f"average reported incidents in {out['month_name']} (2022-2024)")
    return ids, note, list(out.get("data_quality_warnings") or [])


STUB_TOP5 = ("14", "18", "75", "40", "44")  # placeholder only, see _top5_areas


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------
def _as_date(d):
    return d if isinstance(d, date) else date.fromisoformat(str(d))


def get_priced_hotels(check_in, nights, guests, allow_live=True, max_live=DEFAULT_MAX_LIVE):
    """Every hotel with its price info for the exact dates (None when unpriced).

    Returns (hotels dict, stats dict). Hotels outside NYC precincts are never
    sent to the rates API.
    """
    chk_in = _as_date(check_in)
    chk_out = chk_in + timedelta(days=int(nights))
    hotels, pages = load_hotel_list(allow_live)
    st = {"listed": len(hotels), "outside_precincts": 0, "no_price": 0,
          "not_checked": 0, "live_calls": 0, "cache_hits": 0,
          "api_failed": False, "api_error": None, "retrieved": []}
    live_left = max_live if allow_live else 0
    for h in hotels.values():
        h["price"] = None
        h["status"] = "ok"
        if h["area_id"] is None:
            h["status"] = "outside_precincts"
            st["outside_precincts"] += 1
            continue
        name = _rates_name(h["hotel_id"], chk_in, chk_out, guests)
        params = {"hotel_key": h["hotel_id"], "chk_in": chk_in.isoformat(),
                  "chk_out": chk_out.isoformat(), "adults": guests}
        can_live = live_left > 0 and not st["api_failed"]
        try:
            rec = fetch("rates", params, name, allow_live=can_live)
        except Exception as e:  # API failed: stop calling it, use cache only
            st["api_failed"], st["api_error"], rec = True, str(e), None
        if rec is None:
            h["status"] = "not_checked"
            st["not_checked"] += 1
            continue
        if rec["source"] == "live":
            st["live_calls"] += 1
            live_left -= 1
        else:
            st["cache_hits"] += 1
        st["retrieved"].append(rec["retrieved_utc"])
        h["price"] = _price_info(rec, int(nights))
        if h["price"] is None:
            h["status"] = "no_price"
            st["no_price"] += 1
    lr = [p["retrieved_utc"] for p in pages]
    st["list_pages"] = len(pages)
    st["list_retrieved_oldest"] = min(lr) if lr else None
    return hotels, st


def _public(h, guests, chk_in, chk_out, nights):
    p = h["price"]
    return {"hotel_id": h["hotel_id"], "name": h["name"],
            "lat": h["lat"], "lon": h["lon"], "area_id": h["area_id"],
            "neighbourhood": h["neighbourhood"],
            "check_in": chk_in.isoformat(), "check_out": chk_out.isoformat(),
            "nights": nights, "guests": guests, "currency": p["currency"],
            "cheapest_provider": p["cheapest_provider"],
            "nightly_price": p["nightly"], "stay_total": p["stay_total"],
            "taxes_fees": "not included (not reported by Xotelo)",
            "prices_by_site": "; ".join(f"{s['provider']}: {s['nightly']:.0f}" for s in p["sites"]),
            "price_source": p["source"],
            "retrieved_utc": p["retrieved_utc"],
            "cache_age": age_text(p["retrieved_utc"])}


def _sort_key(h):
    return (h["price"]["nightly"], h["name"] or "", h["hotel_id"])


def search_hotels(check_in, nights, guests, budget, month,
                  allow_live=True, max_live=DEFAULT_MAX_LIVE):
    """Task 4 search. budget = max nightly rate per room in USD, before taxes.

    Returns a dict:
      hotels        SafeStay hotels within budget, cheapest first (show these)
      answer_a      cheapest SafeStay hotel within budget, or None
      answer_b      cheapest one outside the month's top-5 incident precincts, or None
      message       text for the user (no-results / API-failure notes)
      how_we_pick   short explanation for the UI
      top5_areas, top5_note, sources, data_status
      data_quality_warnings  Member 1's incident-data caveats (precinct 116);
                    show them wherever the top-five exclusion is shown
      filter_stats  counts for the report ONLY (do not show to end users)
    """
    chk_in = _as_date(check_in)
    nights, guests, month = int(nights), int(guests), int(month)
    if nights < 1 or guests < 1 or not 1 <= month <= 12:
        raise ValueError("nights and guests must be >= 1 and month 1-12")
    chk_out = chk_in + timedelta(days=nights)
    hotels, st = get_priced_hotels(chk_in, nights, guests, allow_live, max_live)

    safestay = sorted((h for h in hotels.values() if h["price"]), key=_sort_key)
    in_budget = [h for h in safestay if h["price"]["nightly"] <= budget]
    top5, top5_note, *extra = _top5_areas(month)
    incident_warnings = extra[0] if extra else []
    outside = [h for h in in_budget if h["area_id"] is not None and h["area_id"] not in top5]

    rows = [_public(h, guests, chk_in, chk_out, nights) for h in in_budget]
    a = rows[0] if rows else None
    b = _public(outside[0], guests, chk_in, chk_out, nights) if outside else None

    msgs = []
    if st["api_failed"]:
        oldest = min(st["retrieved"]) if st["retrieved"] else None
        msgs.append("Live prices from Xotelo failed, so these results use saved "
                    "(cached) prices" + (f", up to {age_text(oldest)} old." if oldest else "."))
    if not rows:
        msgs.append(NO_MATCH_MSG)
    elif b is None:
        msgs.append("No SafeStay hotel within your budget is outside the five "
                    "precincts with the most reported incidents this month.")

    newest = max(st["retrieved"]) if st["retrieved"] else None
    oldest = min(st["retrieved"]) if st["retrieved"] else None
    st.update({"safestay_hotels": len(safestay), "within_budget": len(in_budget),
               "within_budget_outside_top5": len(outside)})
    st.pop("retrieved")
    return {
        "request": {"check_in": chk_in.isoformat(), "check_out": chk_out.isoformat(),
                    "nights": nights, "guests": guests, "budget_per_night": budget,
                    "currency": CURRENCY, "month": month},
        "hotels": rows, "answer_a": a, "answer_b": b,
        "message": " ".join(msgs) or None,
        "how_we_pick": HOW_WE_PICK,
        "top5_areas": top5, "top5_note": top5_note,
        "data_quality_warnings": incident_warnings,
        "sources": SOURCES,
        "data_status": {
            "live_prices_ok": not st["api_failed"],
            "live_calls": st["live_calls"],
            "newest_price_retrieved_utc": newest,
            "oldest_price_retrieved_utc": oldest,
            "oldest_cache_age": age_text(oldest) if oldest else None,
        },
        "filter_stats": st,
    }


def browse_hotels(allow_live=False):
    """Map browse mode (before any search): every hotel inside an NYC precinct.

    Location only, no prices, because prices depend on dates and guests.
    Hotels outside every precinct or without coordinates are left out.
    """
    hotels, _ = load_hotel_list(allow_live)
    rows = [{"hotel_id": h["hotel_id"], "name": h["name"], "lat": h["lat"],
             "lon": h["lon"], "area_id": h["area_id"],
             "neighbourhood": h["neighbourhood"]}
            for h in hotels.values() if h["area_id"] is not None]
    rows.sort(key=lambda r: (r["name"] or "", r["hotel_id"]))
    return rows


def nearby_hotels(hotel_id, check_in, nights, guests, budget=None,
                  radius_km=NEARBY_KM, allow_live=False):
    """Other SafeStay hotels within radius_km (haversine) of hotel_id.

    Same dates/guests as the search, sorted by cheapest nightly rate (ties:
    distance, then name). The selected hotel itself is excluded. budget is
    optional. allow_live is False by default because the search just cached
    every rate needed. Returns {"selected", "hotels", "message", "sources"}.
    """
    chk_in = _as_date(check_in)
    nights, guests = int(nights), int(guests)
    chk_out = chk_in + timedelta(days=nights)
    hotels, _ = get_priced_hotels(chk_in, nights, guests, allow_live)
    sel = hotels.get(hotel_id)
    if sel is None or sel["lat"] is None or sel["lon"] is None:
        return {"selected": None, "hotels": [], "sources": SOURCES,
                "message": f"Hotel {hotel_id} was not found or has no coordinates."}
    out = []
    for h in hotels.values():
        if h["hotel_id"] == hotel_id or not h["price"]:
            continue
        if budget is not None and h["price"]["nightly"] > budget:
            continue
        d = geo.haversine_km(sel["lat"], sel["lon"], h["lat"], h["lon"])
        if d <= radius_km:
            row = _public(h, guests, chk_in, chk_out, nights)
            row["distance_km"] = round(d, 3)
            row["selected_hotel_id"] = hotel_id
            out.append(row)
    out.sort(key=lambda r: (r["nightly_price"], r["distance_km"], r["name"] or ""))
    msg = None if out else (f"No other SafeStay hotels within {radius_km:g} km "
                            "match these dates" + (" and budget." if budget is not None else "."))
    return {"selected": {"hotel_id": hotel_id, "name": sel["name"],
                         "area_id": sel["area_id"], "lat": sel["lat"], "lon": sel["lon"]},
            "hotels": out, "message": msg, "sources": SOURCES}


# ---------------------------------------------------------------------------
# CSV outputs (report evidence)
# ---------------------------------------------------------------------------
HOTEL_COLS = ["hotel_id", "name", "lat", "lon", "area_id", "neighbourhood",
              "in_nyc_precinct", "has_price_for_dates", "safestay_hotel",
              "within_budget", "check_in", "check_out", "nights", "guests",
              "currency", "provider", "nightly_price", "stay_total", "taxes_fees",
              "is_cheapest_provider", "cheapest_provider", "cheapest_nightly",
              "budget_per_night", "price_source", "retrieved_utc", "cache_age"]


def write_t4_hotels(path, check_in, nights, guests, budget, allow_live=False):
    """One row per hotel and booking site (one row with no provider when unpriced).

    This file covers ALL listed hotels so the report can show the filtering.
    """
    chk_in = _as_date(check_in)
    chk_out = chk_in + timedelta(days=int(nights))
    hotels, st = get_priced_hotels(chk_in, nights, guests, allow_live)
    rows = []
    for h in hotels.values():
        p = h["price"]
        base = {"hotel_id": h["hotel_id"], "name": h["name"], "lat": h["lat"],
                "lon": h["lon"], "area_id": h["area_id"] or "",
                "neighbourhood": h["neighbourhood"] or "",
                "in_nyc_precinct": h["area_id"] is not None,
                "has_price_for_dates": p is not None,
                "safestay_hotel": p is not None,
                "within_budget": bool(p and p["nightly"] <= budget),
                "check_in": chk_in.isoformat(), "check_out": chk_out.isoformat(),
                "nights": nights, "guests": guests, "currency": CURRENCY,
                "budget_per_night": budget}
        if p is None:
            rows.append({**base, "price_source": "", "retrieved_utc": "", "cache_age": ""})
            continue
        for s in p["sites"]:
            rows.append({**base, "provider": s["provider"], "nightly_price": s["nightly"],
                         "stay_total": round(s["nightly"] * int(nights), 2),
                         "taxes_fees": "not included (tax field empty)",
                         "is_cheapest_provider": s["provider"] == p["cheapest_provider"],
                         "cheapest_provider": p["cheapest_provider"],
                         "cheapest_nightly": p["nightly"],
                         "price_source": p["source"], "retrieved_utc": p["retrieved_utc"],
                         "cache_age": age_text(p["retrieved_utc"])})
    _write_csv(path, HOTEL_COLS, rows)
    return st


NEARBY_COLS = ["selected_hotel_id", "selected_name", "hotel_id", "name", "distance_km",
               "area_id", "neighbourhood", "lat", "lon", "check_in", "check_out",
               "nights", "guests", "currency", "cheapest_provider", "nightly_price",
               "stay_total", "taxes_fees", "prices_by_site", "price_source",
               "retrieved_utc", "cache_age"]


def write_t4_nearby(path, hotel_ids, check_in, nights, guests, budget=None):
    rows = []
    for hid in hotel_ids:
        res = nearby_hotels(hid, check_in, nights, guests, budget)
        for r in res["hotels"]:
            rows.append({**r, "selected_name": res["selected"]["name"]})
    _write_csv(path, NEARBY_COLS, rows)
    return len(rows)


def _write_csv(path, cols, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
