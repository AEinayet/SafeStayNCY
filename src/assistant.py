"""SafeStay assistant (Member 3, Task 5).

One turn = handle(message):
  1. LLM call 1 (gpt-oss-120b, temperature 0) extracts the seven required JSON
     fields (city, check_in, nights, guests, max_price_per_night, month,
     preferences) plus routing hints, merged with the conversation state.
  2. Python validates everything: dates (future, within about 11 months,
     ambiguous numeric dates), ranges, the city, and what the request needs.
     Missing or invalid information -> a follow-up question (action "ask").
     Other cities, unrelated topics, and payment/reservation -> "decline".
  3. The matching task functions run (Tasks 2, 4, 6, 8) through adapters.
     A teammate function that is not available yet is reported as such;
     nothing is invented in its place.
  4. LLM call 2 writes the answer from the task results only. The shared
     number checker must pass before the text is shown; otherwise the result
     tables are shown with a clear "summary could not be verified" note.

Everything the app needs comes back in one dict (see Assistant.handle).
"""

import csv
import json
import os
import re
import time
from datetime import date, timedelta

import cache
import config
import llm_client
import number_check

FIELDS = ("city", "check_in", "nights", "guests", "max_price_per_night", "month",
          "preferences")
INTENTS = ("hotels", "outlook", "best_months", "places", "off_topic", "payment",
           "unclear")
MAX_AHEAD_DAYS = 335            # "about 11 months" of future check-in dates
MAX_NIGHTS, MAX_GUESTS = 30, 8
DATA_PERIOD = {"incident_years": "2022-2024", "temperature_years": "2020-2024",
               "incident_first_year": 2022, "incident_last_year": 2024,
               "temperature_first_year": 2020, "target_temperature_f": 70}
# Cached hotel scenario for attraction questions that give no dates (disclosed
# in every such answer). Same request as outputs/t4_hotels.csv.
PLACES_SCENARIO = {"check_in": "2027-03-15", "nights": 3, "guests": 2,
                   "max_price_per_night": 250}
ATTRACTIONS_CSV = os.path.join(config.DATA, "processed", "attractions.csv")
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]

DECLINE_CITY = ("Sorry, SafeStay only covers New York City, so I can't help with "
                "{city}. Ask me about hotels, reported incidents, the best months "
                "or places to visit in New York.")
DECLINE_TOPIC = ("Sorry, I can only help with trips to New York City: hotel prices, "
                 "reported incidents by police precinct, the best months to visit "
                 "and places to see.")
DECLINE_PAYMENT = ("I can't make reservations or take payment details: SafeStay only "
                   "searches and compares hotel prices. Please don't share card "
                   "details here. I can find and compare hotels for your dates; "
                   "you would then book on the provider's own site.")
NO_BOOKING_NOTE = ("Note: SafeStay searches and compares prices; it does not make "
                   "reservations.")
ASK_TEXT = {
    "check_in": "your check-in date (for example 2027-03-12)",
    "nights": "how many nights you will stay",
    "guests": "how many guests (adults)",
    "max_price_per_night": "your maximum price per night in USD",
    "month": "which month you plan to travel",
    "city": "which city you mean (SafeStay covers New York City only)",
}


# ---------------------------------------------------------------------------
# Relative-date hints (computed in Python so the model need not do date maths)
# ---------------------------------------------------------------------------
def date_hints(today):
    wd = today.weekday()                         # Monday = 0
    this_sat = today + timedelta(days=(5 - wd) % 7)
    nm = today.month % 12 + 1
    return {
        "today": today.isoformat(), "weekday": today.strftime("%A"),
        "tomorrow": (today + timedelta(days=1)).isoformat(),
        "this_weekend_friday": (this_sat - timedelta(days=1)).isoformat(),
        "next_weekend_friday": (this_sat + timedelta(days=6)).isoformat(),
        "next_friday": (today + timedelta(days=((4 - wd) % 7) or 7)).isoformat(),
        "next_month": nm,
        "latest_allowed_check_in": (today + timedelta(days=MAX_AHEAD_DAYS)).isoformat(),
    }


EXTRACT_SYSTEM = """You extract travel request details for SafeStay, a New York City trip planner.
Return ONLY one JSON object with exactly these keys:
{"city": string or null, "check_in": "YYYY-MM-DD" or null, "nights": integer or null,
 "guests": integer or null, "max_price_per_night": number or null, "month": integer 1-12 or null,
 "preferences": list of short lowercase strings,
 "intent": "hotels" | "outlook" | "best_months" | "places" | "off_topic" | "payment" | "unclear",
 "wants_nearby": boolean, "near_place": string or null,
 "outlook_list": "most" | "increase" | "fewest" | "precinct" | null, "precinct": string or null,
 "months_to_compare": list of integers, "wants_area_to_stay": boolean}

Rules:
- Merge the PREVIOUS STATE with the NEW MESSAGE: keep earlier values unless the new message changes them. Keep the earlier intent when the new message only adds details.
- city: copy the city the user names, whatever it is: "Miami", "Boston", "Paris" must be returned as written (SafeStay will decline them; never drop them). Use "New York" for New York, NYC, Manhattan, Brooklyn, Queens, the Bronx, Staten Island. null only when no city is named. "my city" is null. Never infer the city from a landmark or context (a request about "Union Square" with no city named has city null).
- Use the DATE HINTS for relative dates ("next weekend" = next_weekend_friday, "next Friday" = next_friday). Never guess a missing date. If a numeric date like 3/4/2027 could be day/month or month/day, set check_in to null.
- "next month" without a day sets month to next_month and leaves check_in null.
- month: the month the user names, else the check-in month, else null.
- nights and guests: integers exactly as stated ("just me" = 1, "two adults" = 2). Keep 0 or negative values if stated; do not fix them.
- max_price_per_night: the nightly budget in USD as a number ("under $150 a night" = 150). Keep 0 if stated.
- preferences: every wish or criterion in the user's own words, lowercase, one short phrase each; keep descriptive words and the full criterion. Examples (illustrative, not exhaustive): "somewhere cosy" -> ["cosy"]; "least reported incidents" -> ["fewest reported incidents"]; "the biggest drop" -> ["largest decrease"]; "compare Expedia and Hotels.com for the two cheapest hotels" -> ["compare expedia and hotels.com", "cheapest two"]; "which area to stay in for nightlife" -> ["nightlife", "area to stay"]; "things to do" -> ["places to visit"]; "May or October" -> ["compare may and october"]; "in Precinct 75" -> ["precinct 75"]; "close to Times Square" -> ["near times square"]; "cheaper alternatives close by" -> ["cheaper nearby"]. [] if none.
- intent: hotels = find or compare hotels or prices; outlook = reported incidents by area/precinct for a month; best_months = when to visit; places = attractions, places to visit, or which area to stay in; payment = the user asks you to reserve, pay, or gives card details; off_topic = anything not about a New York trip; unclear = a trip request with no clear task.
- "Book me ..." without payment details is intent hotels (SafeStay compares prices, it does not book).
- wants_nearby: true when the user asks for other/cheaper hotels nearby. near_place: a landmark the hotel should be near, else null.
- outlook_list: most = most incidents, increase = biggest rise / seasonal increase, fewest = fewest/least incidents, precinct = one named precinct (put its number in precinct).
- wants_area_to_stay: true when the user asks which neighbourhood/area to stay in.
"""


def _extract_prompt(state, message, today):
    prev = {k: state.get(k) for k in FIELDS + ("intent", "wants_nearby", "near_place",
                                                 "outlook_list", "precinct",
                                                 "months_to_compare", "wants_area_to_stay")}
    return ("DATE HINTS: " + json.dumps(date_hints(today)) +
            "\nPREVIOUS STATE: " + json.dumps(prev) +
            "\nNEW MESSAGE: " + message)


# ---------------------------------------------------------------------------
# Validation (pure Python, testable without an LLM)
# ---------------------------------------------------------------------------
AMBIGUOUS_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b")
PAYMENT_WORDS = re.compile(r"\b(credit card|debit card|card number|cvv|pay (?:for|with)|"
                           r"payment|reserve|reservation)\b", re.I)


def is_nyc(city):
    return city is None or str(city).strip().lower() in config.CITY_ALIASES


def _to_int(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if f == int(f) else None


def _to_num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(str(v).replace("$", "").replace(",", ""))
    except ValueError:
        return None


def normalize_fields(raw, message, today):
    """Clean the LLM output into the seven fields + hints; returns (fields, hints, notes)."""
    f = {}
    f["city"] = (str(raw.get("city")).strip() or None) if raw.get("city") else None
    if f["city"] and f["city"].lower() in config.CITY_ALIASES:
        f["city"] = "New York"
    ci = raw.get("check_in")
    notes = []
    try:
        f["check_in"] = date.fromisoformat(str(ci)).isoformat() if ci else None
    except ValueError:
        f["check_in"] = None
        notes.append("check_in_unreadable")
    m = AMBIGUOUS_DATE.search(message)
    if m:
        a, b = int(m[1]), int(m[2])
        if a != b and a <= 12 and b <= 12:
            f["check_in"] = None
            notes.append("ambiguous_date")
    f["nights"] = _to_int(raw.get("nights"))
    f["guests"] = _to_int(raw.get("guests"))
    f["max_price_per_night"] = _to_num(raw.get("max_price_per_night"))
    if f["max_price_per_night"] is not None and f["max_price_per_night"] == int(f["max_price_per_night"]):
        f["max_price_per_night"] = int(f["max_price_per_night"])
    f["month"] = _to_int(raw.get("month"))
    if f["check_in"]:
        f["month"] = date.fromisoformat(f["check_in"]).month
    if f["month"] is not None and not 1 <= f["month"] <= 12:
        f["month"] = None
    prefs = raw.get("preferences") or []
    f["preferences"] = [str(p).strip().lower() for p in prefs if str(p).strip()] \
        if isinstance(prefs, list) else []

    intent = raw.get("intent") if raw.get("intent") in INTENTS else "unclear"
    if PAYMENT_WORDS.search(message) and re.search(r"card|pay", message, re.I):
        intent = "payment"
    hints = {"intent": intent,
             "wants_nearby": bool(raw.get("wants_nearby")),
             "near_place": raw.get("near_place") or None,
             "outlook_list": raw.get("outlook_list") if raw.get("outlook_list") in
             ("most", "increase", "fewest", "precinct") else None,
             "precinct": str(_to_int(raw.get("precinct"))) if _to_int(raw.get("precinct")) else None,
             "months_to_compare": [x for x in (_to_int(v) for v in raw.get("months_to_compare") or [])
                                   if x and 1 <= x <= 12],
             "wants_area_to_stay": bool(raw.get("wants_area_to_stay"))}
    return f, hints, notes


def problems(fields, today):
    """{field: reason} for values that are present but invalid."""
    p = {}
    if fields["check_in"]:
        d = date.fromisoformat(fields["check_in"])
        if d <= today:
            p["check_in"] = f"{d.isoformat()} is not in the future"
        elif d > today + timedelta(days=MAX_AHEAD_DAYS):
            p["check_in"] = (f"{d.isoformat()} is too far ahead; prices are only available "
                             f"up to about 11 months ahead "
                             f"({(today + timedelta(days=MAX_AHEAD_DAYS)).isoformat()})")
    if fields["nights"] is not None and not 1 <= fields["nights"] <= MAX_NIGHTS:
        p["nights"] = f"nights must be between 1 and {MAX_NIGHTS}"
    if fields["guests"] is not None and not 1 <= fields["guests"] <= MAX_GUESTS:
        p["guests"] = f"guests must be between 1 and {MAX_GUESTS}"
    b = fields["max_price_per_night"]
    if b is not None and not 0 < b <= 10000:
        p["max_price_per_night"] = "the nightly budget must be more than $0"
    return p


def needed(intent, hints, fields):
    """Fields the requested action needs (only those; no irrelevant questions)."""
    if intent == "hotels":
        return ["check_in", "nights", "guests", "max_price_per_night"]
    if intent == "outlook":
        return ["month"]
    if intent == "places":
        # Priced area recommendations need real dates; attractions alone need a month.
        if hints["wants_area_to_stay"] or fields["max_price_per_night"] is not None:
            return ["check_in", "nights", "guests", "max_price_per_night"]
        return ["month"]
    return []


def decide(fields, hints, notes, today):
    """('decline'|'ask'|'route', payload) from validated fields."""
    intent = hints["intent"]
    if intent == "payment":
        return "decline", DECLINE_PAYMENT
    if fields["city"] and not is_nyc(fields["city"]):
        return "decline", DECLINE_CITY.format(city=fields["city"])
    if intent == "off_topic":
        return "decline", DECLINE_TOPIC
    if intent == "unclear":
        return "ask", ("I can help with New York hotel prices, reported incidents by "
                       "police precinct for a month, the best months to visit, or places "
                       "to see. What would you like to do?")
    bad = problems(fields, today)
    if "ambiguous_date" in notes:
        bad["check_in"] = ("that date could mean two different days; please write it "
                           "like 2027-03-04 or March 4, 2027")
    missing = [k for k in needed(intent, hints, fields)
               if fields[k] is None and k not in bad]
    if bad or missing:
        parts = []
        if bad:
            parts.append("I need to fix " + "; ".join(f"{k.replace('_', ' ')}: {v}"
                                                     for k, v in bad.items()) + ".")
        if missing:
            parts.append("Please tell me " + ", ".join(ASK_TEXT[k] for k in missing) + ".")
        return "ask", " ".join(parts)
    return "route", intent


# ---------------------------------------------------------------------------
# Adapters to teammates' functions (missing ones are reported, never faked)
# ---------------------------------------------------------------------------
class Unavailable(RuntimeError):
    pass


def _import(names):
    for mod, fn in names:
        try:
            m = __import__(mod)
            if hasattr(m, fn):
                return getattr(m, fn)
        except ImportError:
            continue
    raise Unavailable(f"{names[0][1]}() is not in the repository yet")


def _records(obj):
    """DataFrame / list / dict -> list of plain dicts."""
    if obj is None:
        return []
    if hasattr(obj, "to_dict") and hasattr(obj, "columns"):
        return obj.to_dict("records")
    if isinstance(obj, dict):
        return [obj]
    return [r for r in obj if isinstance(r, dict)]


def _tables(result):
    """All list-of-dict or DataFrame values in a result dict, by key."""
    out = {}
    if isinstance(result, dict):
        for k, v in result.items():
            if hasattr(v, "columns") or (isinstance(v, list) and v and isinstance(v[0], dict)):
                out[k] = _records(v)
            elif isinstance(v, dict):
                for k2, v2 in v.items():
                    if hasattr(v2, "columns") or (isinstance(v2, list) and v2 and isinstance(v2[0], dict)):
                        out[f"{k}.{k2}"] = _records(v2)
    return out


TASKS = {
    "outlook": lambda: _import([("outlook", "get_outlook"), ("incidents", "get_outlook")]),
    "best_months": lambda: _import([("best_months", "get_best_months")]),
    "hotels": lambda: _import([("hotels", "search_hotels")]),
    "nearby": lambda: _import([("hotels", "nearby_hotels")]),
    "places": lambda: _import([("places", "get_places")]),
}


def _sources(result, default):
    s = result.get("sources") if isinstance(result, dict) else None
    if isinstance(s, str):
        return [s]
    return list(s) if s else list(default)


def _landmark(name):
    """(name, lat, lon) of an OSM attraction matching name, for 'near X' requests."""
    if not name or not os.path.exists(ATTRACTIONS_CSV):
        return None
    q = name.lower().strip()
    best = None
    with open(ATTRACTIONS_CSV, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            n = (r.get("name") or "").lower()
            if q == n or q in n:
                score = (q != n, len(n))
                if best is None or score < best[0]:
                    best = (score, r)
    if not best:
        return None
    r = best[1]
    return r["name"], float(r["lat"]), float(r["lon"])


# ---------------------------------------------------------------------------
# Route runners: each returns (evidence rows, tables, sources, data_status, notes)
# ---------------------------------------------------------------------------
HOTEL_EVIDENCE_COLS = ("name", "area_id", "neighbourhood", "nightly_price", "stay_total",
                       "cheapest_provider", "prices_by_site", "currency", "check_in",
                       "check_out", "nights", "guests", "price_source", "cache_age")


def _slim(row, cols):
    return {k: row.get(k) for k in cols if k in row}


NO_SAVED_PRICES = ("There are no saved hotel prices for these dates yet. Turn on Live hotel prices "
                   "to fetch them (this takes about 2 minutes), or try other dates.")
_ISO = re.compile(r"`?\b(\d{4})-(\d{2})-(\d{2})\b`?")


def pretty_dates(text):
    """2024-12-18 -> December 18, 2024 for display (after the number check has run)."""
    def fmt(m):
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return m.group(0)
        return f"{MONTH_NAMES[d.month - 1]} {d.day}, {d.year}"
    return _ISO.sub(fmt, number_check.normalize_text(text or "")).replace("`", "")


def run_hotels(f, hints, allow_live):
    search = TASKS["hotels"]()
    res = search(f["check_in"], f["nights"], f["guests"], f["max_price_per_night"],
                 f["month"], allow_live=allow_live)
    hotels = res.get("hotels") or []
    fs = res.get("filter_stats") or {}
    # No hotel checked at all: no saved prices for these dates and live calls are off.
    # Say so instead of "no hotels match", which would be untrue.
    no_saved_prices = (not hotels and not allow_live and not fs.get("cache_hits")
                       and fs.get("not_checked", 0) > 0)
    if no_saved_prices:
        notes = [NO_SAVED_PRICES]
    else:
        notes = [res["message"]] if res.get("message") else []
    if res.get("top5_note", "").startswith("STUB"):
        notes.append("The five precincts used for 'outside the top five' are a "
                     "placeholder until Member 1's incident results are connected.")
    notes.extend(res.get("data_quality_warnings") or [])
    evidence = []
    tables = {}
    selected = None
    lm = _landmark(hints.get("near_place")) if hints.get("near_place") else None
    if lm and hotels:
        import geo
        for h in hotels:
            h["distance_to_landmark_km"] = round(geo.haversine_km(lm[1], lm[2], h["lat"], h["lon"]), 2)
        near = sorted(hotels, key=lambda h: (h["distance_to_landmark_km"], h["nightly_price"]))
        selected = near[0]
        evidence.append({"role": f"closest hotel within budget to {lm[0]}",
                         **_slim(selected, HOTEL_EVIDENCE_COLS),
                         "distance_to_landmark_km": selected["distance_to_landmark_km"]})
        tables[f"Hotels within budget nearest {lm[0]}"] = [
            {**_slim(h, HOTEL_EVIDENCE_COLS), "distance_to_landmark_km": h["distance_to_landmark_km"]}
            for h in near[:10]]
    elif hints.get("near_place"):
        notes.append(f"I could not locate '{hints['near_place']}' in our OpenStreetMap "
                     "attraction list, so results are not sorted by distance to it.")
    if res.get("answer_a"):
        evidence.append({"role": "cheapest within budget", **_slim(res["answer_a"], HOTEL_EVIDENCE_COLS)})
    if res.get("answer_b"):
        evidence.append({"role": "cheapest within budget outside the 5 precincts with most reported incidents",
                         **_slim(res["answer_b"], HOTEL_EVIDENCE_COLS)})
    tables["Hotels within budget (cheapest first)"] = [_slim(h, HOTEL_EVIDENCE_COLS) for h in hotels]
    map_hotels = [{"name": h["name"], "lat": h["lat"], "lon": h["lon"],
                   "nightly_price": h["nightly_price"], "area_id": h["area_id"]} for h in hotels]
    if hints.get("wants_nearby") and (selected or res.get("answer_a")):
        sel = selected or res["answer_a"]
        nb = TASKS["nearby"]()(sel["hotel_id"], f["check_in"], f["nights"], f["guests"],
                               budget=f["max_price_per_night"])
        cheaper = [h for h in nb.get("hotels", []) if h["nightly_price"] < sel["nightly_price"]]
        rows = [{**_slim(h, HOTEL_EVIDENCE_COLS), "distance_km": h["distance_km"]} for h in cheaper[:10]]
        tables[f"Cheaper hotels within 2 km of {sel['name']}"] = rows
        evidence.append({"role": f"cheaper hotels within 2 km of {sel['name']}",
                         "count": len(cheaper), "hotels": rows[:5]})
        if not cheaper:
            notes.append(f"No cheaper hotel within 2 km of {sel['name']} matches your dates and budget.")
    ds = res.get("data_status") or {}
    status = {"prices": "live" if ds.get("live_calls") else "cached",
              "live_prices_ok": ds.get("live_prices_ok"),
              "newest_price_retrieved_utc": ds.get("newest_price_retrieved_utc"),
              "oldest_cache_age": ds.get("oldest_cache_age"),
              "hotels_within_budget": len(hotels),
              # hotels.py keeps its own Xotelo cache; pass its call counts on (Task 7)
              "xotelo_live_calls": (res.get("filter_stats") or {}).get("live_calls", 0),
              "xotelo_cached_reads": (res.get("filter_stats") or {}).get("cache_hits", 0)}
    if no_saved_prices:
        evidence.append({"role": "search summary", "prices_checked": 0,
                         "reason": NO_SAVED_PRICES})
        return evidence, tables, _sources(res, []), status, notes, {"hotels": map_hotels}
    evidence.append({"role": "search summary", "hotels_within_budget": len(hotels),
                     "budget_per_night": f["max_price_per_night"], "currency": "USD",
                     "taxes_fees": "not included", "oldest_cache_age": ds.get("oldest_cache_age")})
    return evidence, tables, _sources(res, []), status, notes, {"hotels": map_hotels}


def run_outlook(f, hints, allow_live):
    res = TASKS["outlook"]()(f["month"])
    tables = _tables(res)
    pick = hints.get("outlook_list") or "most"
    keys = {"most": ("most",), "increase": ("increase", "rise", "seasonal"),
            "fewest": ("fewest", "least", "lowest")}
    evidence, shown = [], {}
    if pick == "precinct" and hints.get("precinct"):
        full = max(tables.values(), key=len) if tables else []
        rows = [r for r in full if str(r.get("area_id")) == hints["precinct"]]
        shown[f"Precinct {hints['precinct']}"] = rows
        evidence = rows
    else:
        for name, rows in tables.items():
            if any(w in name.lower() for w in keys.get(pick, ("most",))):
                shown[name] = rows
                evidence = rows
                break
        if not shown:                         # unknown key names: show the short lists
            for name, rows in tables.items():
                if len(rows) <= 10:
                    shown[name] = rows
                    evidence += rows
    notes = ["Counts are reported incidents (NYPD complaints 2022-2024), not a measure "
             "of personal risk or a guarantee of safety."]
    return evidence, shown, _sources(res, ["NYPD Complaint Data (qgea-i56i), 2022-2024"]), {}, notes, {}


def run_best_months(f, hints, allow_live):
    res = TASKS["best_months"]()()
    rows = _records(res.get("months") or res.get("rows") or res.get("table")
                    if isinstance(res, dict) else res)
    if not rows and isinstance(res, dict):
        t = _tables(res)
        rows = max(t.values(), key=len) if t else []
    want = hints.get("months_to_compare") or []
    evidence = rows
    if want:
        evidence = [r for r in rows if _to_int(r.get("month")) in want] or rows
    return (evidence, {"Best months (all 12)": rows},
            _sources(res, ["city_temperature.csv (New York, 2020-2024)",
                           "NYPD Complaint Data (qgea-i56i), 2022-2024"]), {}, [], {})


def run_places(f, hints, allow_live):
    scenario_note = []
    ci, n, g, b = f["check_in"], f["nights"], f["guests"], f["max_price_per_night"]
    if ci is None:
        s = PLACES_SCENARIO
        ci, n, g, b = s["check_in"], s["nights"], s["guests"], s["max_price_per_night"]
        scenario_note.append(f"Hotel context uses our saved price scenario ({ci}, {n} nights, "
                             f"{g} guests, budget ${b} a night), not live prices for your trip.")
    res = TASKS["places"]()(f["month"], ci, n, g, b)
    tables = _tables(res)
    evidence = []
    for name, rows in tables.items():
        if len(rows) <= 10 and not name.startswith("map_points"):   # map rows repeat the top 10
            evidence += rows
    pts = res.get("map_points") if isinstance(res, dict) else None
    return (evidence, tables, _sources(res, ["OpenStreetMap contributors via Overpass API"]),
            {}, scenario_note, pts or {})


RUNNERS = {"hotels": run_hotels, "outlook": run_outlook,
           "best_months": run_best_months, "places": run_places}


# ---------------------------------------------------------------------------
# LLM call 2: answer from results only, then the number check
# ---------------------------------------------------------------------------
ANSWER_SYSTEM = """You are SafeStay, a New York City trip assistant. Write a short, helpful answer (at most 120 words) to the user's request using ONLY the EVIDENCE JSON.
Rules:
- Copy every number exactly as it appears in the evidence, next to the item it belongs to. Do not calculate new numbers, totals, differences or percentages.
- Write numbers as digits. Prices are USD per night before taxes and fees unless the evidence says otherwise.
- Say "reported incidents", never "dangerous" or "safe areas". Incident counts are not a measure of personal risk.
- SafeStay compares prices; it never books or takes payment.
- If the evidence is empty or says nothing matches, say so plainly and suggest one change (e.g. a higher budget).
- Plain text or a short list. No tables. Do not mention JSON or "evidence", and write plain words instead of field names (say "per night", not "nightly_price")."""


def _round(obj, nd=2):
    """Round floats in nested evidence so answers read naturally (checked on the same values)."""
    if isinstance(obj, float):
        return round(obj, nd)
    if isinstance(obj, dict):
        return {k: _round(v, nd) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_round(v, nd) for v in obj]
    return obj


def _answer_prompt(message, fields, evidence, notes):
    return ("USER REQUEST: " + message +
            "\nREQUEST DETAILS: " + json.dumps(fields) +
            "\nNOTES: " + json.dumps(notes) +
            "\nEVIDENCE: " + json.dumps(evidence, default=str))


# ---------------------------------------------------------------------------
# The conversation
# ---------------------------------------------------------------------------
class Assistant:
    """Keeps conversation state; handle(message) returns one result dict:

    {"action": "answer"|"ask"|"decline"|"error", "text", "fields" (7 keys),
     "intent", "route": [...], "tables": {title: rows}, "sources": [...],
     "data_status": {...}, "notes": [...], "map_points": {...},
     "check": number-check result or None, "llm_calls": int,
     "api_calls": cache stats, "elapsed_s": float, "fallback_used": bool}
    """

    def __init__(self, llm=None, today=None, allow_live=True):
        self.llm = llm or llm_client.chat
        self.today = today or date.today()
        self.allow_live = allow_live
        self.reset()

    def reset(self):
        self.state = {k: None for k in FIELDS}
        self.state["preferences"] = []
        self.history = []

    # -- LLM call 1 ---------------------------------------------------------
    def _extract(self, message):
        prompt = _extract_prompt(self.state, message, self.today)
        last_err = None
        for _ in range(2):                         # one retry on malformed JSON
            r = self.llm(EXTRACT_SYSTEM, prompt, json_mode=True)
            self._calls += 1
            self._fallback |= bool(r.get("fallback_used"))
            if r.get("fallback_reason"):
                self._fb_reasons.append(r["fallback_reason"][:200])
            try:
                raw = llm_client.parse_json(r["text"])
                if isinstance(raw, dict):
                    return raw
            except ValueError as e:
                last_err = e
            prompt += "\nYour last reply was not one valid JSON object. Reply with JSON only."
        raise llm_client.LLMError(f"extraction failed: {last_err}")

    def handle(self, message):
        t0 = time.time()
        cache.reset_stats()
        self._calls, self._fallback, self._fb_reasons = 0, False, []
        out = {"action": None, "text": "", "fields": None, "intent": None, "route": [],
               "tables": {}, "sources": [], "data_status": {}, "notes": [],
               "map_points": {}, "check": None}
        try:
            raw = self._extract(message)
            fields, hints, notes = normalize_fields(raw, message, self.today)
            out["fields"], out["intent"] = fields, hints["intent"]
            verdict, payload = decide(fields, hints, notes, self.today)
            if verdict == "decline":
                out.update(action="decline", text=payload)
                self.reset()                       # a declined request starts fresh
            elif verdict == "ask":
                text = payload
                if re.search(r"\bbook\b", message, re.I):
                    text = NO_BOOKING_NOTE + " " + text
                out.update(action="ask", text=text)
                self.state = {**fields, **hints}
            else:
                self.state = {**fields, **hints}
                self._answer(message, fields, hints, payload, out)
        except Unavailable as e:
            out.update(action="error", text=(f"That part of SafeStay isn't available yet "
                                             f"({e}), so I can't answer this request without "
                                             "inventing results."))
        except (llm_client.LLMError, cache.ApiError) as e:
            out.update(action="error", text=("Sorry, the language model or a data service "
                                             f"is unavailable right now: {e}"))
        out["fields"] = out["fields"] or {k: self.state.get(k) for k in FIELDS}
        out["llm_calls"] = self._calls
        out["fallback_used"] = self._fallback
        out["fallback_reasons"] = self._fb_reasons
        totals = dict(cache.stats_snapshot().get("_totals", {}))
        ds = out.get("data_status") or {}
        totals["api_live"] = totals.get("api_live", 0) + (ds.get("xotelo_live_calls") or 0)
        totals["api_cache"] = totals.get("api_cache", 0) + (ds.get("xotelo_cached_reads") or 0)
        out["api_calls"] = totals
        out["elapsed_s"] = round(time.time() - t0, 2)
        self.history.append({"user": message, "assistant": out["text"], "action": out["action"]})
        return out

    def _answer(self, message, fields, hints, intent, out):
        route = [intent] + (["nearby"] if intent == "hotels" and hints.get("wants_nearby") else [])
        evidence, tables, sources, status, notes, pts = RUNNERS[intent](fields, hints, self.allow_live)
        evidence = _round(evidence)        # 27.666666666667 -> 27.67 before the LLM copies it
        if intent == "places" and fields["check_in"] is None:
            pass                                   # scenario note already added
        out.update(route=route, tables=tables, sources=sources, data_status=status,
                   notes=notes, map_points=pts)
        if re.search(r"\bbook\b", message, re.I):
            notes = notes + [NO_BOOKING_NOTE]
        facts = {**{k: v for k, v in fields.items() if k != "preferences"}, **DATA_PERIOD,
                 "month_name": MONTH_NAMES[fields["month"] - 1] if fields["month"] else None}
        if fields["check_in"] and fields["nights"]:
            facts["check_out"] = (date.fromisoformat(fields["check_in"]) +
                                  timedelta(days=fields["nights"])).isoformat()
        rows = evidence + [{"note": n} for n in notes]

        def generate(feedback):
            r = self.llm(ANSWER_SYSTEM, _answer_prompt(message, fields, evidence, notes) + feedback)
            self._calls += 1
            self._fallback |= bool(r.get("fallback_used"))
            if r.get("fallback_reason"):
                self._fb_reasons.append(r["fallback_reason"][:200])
            return r["text"]

        res = number_check.checked_generate(generate, rows, facts, max_attempts=3)
        out["check"] = res["checks"][-1]
        out["check_attempts"] = res["attempts"]
        if res["ok"]:
            out.update(action="answer", text=pretty_dates(res["text"]))
        else:
            out.update(action="answer", text=(
                "I couldn't write a summary whose numbers all match the data, so here "
                "are the results as tables instead."), summary_verified=False)
        out["summary_verified"] = res["ok"]
