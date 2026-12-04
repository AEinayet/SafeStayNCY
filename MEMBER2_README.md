# SafeStay: Member 2 work (Tasks 4 and 8, geography)

Hi team, this is everything I (Member 2) have so far. It runs with plain Python 3
(standard library only; `certifi` is optional on macOS) and all API replies are
cached in the repo, so you can use it without calling Xotelo or Overpass again.

## Status

| Part | Status |
|---|---|
| Precinct boundaries (y76i-bdw7) | Done. 78 precincts, `area_id` = precinct number as a string, e.g. `"14"`. |
| `geo.py` (point-in-precinct, haversine) | Done, tested. |
| Task 4 hotel search | Done. 1,013 hotels listed, 1,001 inside a precinct, 447 have prices for Mar 15 to 18, 2027 (2 guests). |
| Task 4 outputs | `t4_hotels.csv`, `t4_nearby.csv`, `t4_search_summary.json` done. |
| Task 8 attractions | Step 1 done: 2,498 named attractions placed in precincts. Ranking, scores and `get_places()` still to come. |

All 24 tests pass: `python3 -m pytest -q tests`

## File structure

```
SafeStay/
├── src/                      Code other modules import
│   ├── geo.py                Point-in-precinct (ray casting), haversine distance, load precincts
│   ├── hotels.py             Task 4: search_hotels(), nearby_hotels(), browse_hotels()
│   └── places.py             Task 8: fetch attractions from OpenStreetMap, place them in precincts
├── scripts/                  Things you run from the SafeStay folder
│   ├── run_t4.py             Rebuilds the three Task 4 output files (cache only by default)
│   ├── fetch_xotelo.py       Downloads hotels + prices from Xotelo into the cache
│   ├── check_empty_rates.py  Re-checks hotels with no price on a nearer date
│   └── fetch_overpass.py     Downloads attractions (one call) and writes attractions.csv
├── tests/                    pytest tests (fake API, never calls the internet)
├── data/
│   ├── raw/                  Precinct GeoJSON exactly as downloaded (y76i-bdw7, 2026-12-03)
│   ├── processed/
│   │   ├── precincts.geojson Cleaned precincts with area_id and neighbourhood ("Precinct 14")
│   │   └── attractions.csv   2,498 attractions with area_id, category, has_wiki
│   └── cache/                Every API reply, with request + retrieval time (do not delete)
│       ├── xotelo/           Hotel list pages (list_*) and prices per hotel (rates_*)
│       └── overpass/         The single OpenStreetMap attractions reply
└── outputs/
    ├── t4_hotels.csv         Every hotel x booking site, with the filter it passed or failed
    ├── t4_nearby.csv         Hotels within 2 km of two selected hotels
    └── t4_search_summary.json  Answers (a) and (b), counts, sources, cache age
```

## What each member needs from me

### Member 1 (incidents, outlook, best months)
- **`data/processed/precincts.geojson`**: use it to drop incidents outside NYC and to
  join on `area_id`. Normalise `addr_pct_cd` the same way I do:
  `geo.normalize_area_id(value)` turns `14`, `14.0` or `"014"` into `"14"`.
- **`src/geo.py`** if you want to place points yourself: `geo.load_precincts(path)` then
  `geo.find_area(lat, lon, precincts)` returns the area_id, or `None` outside NYC.
- **What I need from you:** `get_outlook(month)` returning the five precincts with the
  highest total average incidents for that month (a list of `area_id`s, or dicts with
  `area_id`, or a dict with a `top5_areas` key all work). Task 4 uses it to exclude
  those areas, and Task 8 needs the per-precinct incident numbers for the month.
  Right now `hotels.py` imports it from `src/incidents.py`; if you put it in
  `src/outlook.py` instead, tell me and I will change one line. Until then a clearly
  labelled STUB top five (14, 18, 75, 40, 44) is used.

### Member 3 (app, assistant, evaluation)
- **`src/hotels.py`**, the functions for the app:
  ```python
  import sys; sys.path.insert(0, "src")
  import hotels as H
  r = H.search_hotels("2027-03-15", 3, 2, 250, 3, allow_live=False)
  # args: check_in, nights, guests, nightly budget (USD), month.
  # allow_live=False = cache only; leave it True (default) for the live demo search
  r["hotels"]      # hotels to show, cheapest first
  r["answer_a"]    # cheapest SafeStay hotel within budget (or None)
  r["answer_b"]    # cheapest one outside the month's top-5 incident precincts (or None)
  r["message"], r["sources"], r["data_status"]   # text, sources, retrieval time + cache age
  H.nearby_hotels("g60763-d9015308", "2027-03-15", 3, 2)   # other hotels within 2 km
  H.browse_hotels()                                       # map pins before a search (no prices)
  ```
  `filter_stats` in the result is for the report only, not for users.
- **`outputs/t4_hotels.csv`, `t4_nearby.csv`, `t4_search_summary.json`** for the report
  and evaluation.
- **`data/processed/attractions.csv`** has `lat`/`lon` for the map now; `get_places(month,
  check_in, nights, guests, budget)` is coming with Task 8.
- **Price conventions:** USD, per room per night, for the given number of adults, BEFORE
  taxes and fees (Xotelo leaves the tax field empty). Stay total = nightly x nights. A
  hotel's price is its cheapest booking site; every site's price is kept. Hotels with no
  price for the exact dates are never shown with a made-up price.
- **Map credit:** attractions are © OpenStreetMap contributors (ODbL); please show that on the map.
- **Shared files:** I added a starter `.gitignore` (ignores `.env`, caches of Python,
  `.DS_Store`). You own it and `README.md`, so change anything you like.

## How to re-run my parts

```bash
cd SafeStay
python3 -m pytest -q tests                 # 24 tests, no internet
python3 scripts/run_t4.py --check-in 2027-03-15 --nights 3 --guests 2 --budget 250 --month 3
python3 scripts/fetch_overpass.py          # uses the cache; no internet call if cached
```

Add `--live` to `run_t4.py` only for the demo's live search (it waits at least 1 s between calls).

## Sources
- NYC Police Precincts, NYC Open Data dataset y76i-bdw7 (downloaded 2026-12-03)
- Xotelo API, location_key g60763 (New York City)
- OpenStreetMap via the Overpass API, © OpenStreetMap contributors, ODbL
