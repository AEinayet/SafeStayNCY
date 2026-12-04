"""Tests for src/places.py with a fake Overpass reply (never calls Overpass)."""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import geo
import places as P

PRECINCTS = geo.load_precincts(P.PRECINCTS_PATH)


def _rec(elements):
    return {"endpoint": P.ENDPOINT, "retrieved_utc": "2026-12-04T00:00:00+00:00",
            "response": {"elements": elements}}


ELEMENTS = [
    {"type": "node", "id": 1, "lat": 40.7794, "lon": -73.9632,
     "tags": {"tourism": "museum", "name": "The Met", "wikidata": "Q160236"}},
    {"type": "node", "id": 1, "lat": 40.7794, "lon": -73.9632,       # same OSM id again
     "tags": {"tourism": "museum", "name": "The Met"}},
    {"type": "way", "id": 1, "center": {"lat": 40.8506, "lon": -73.8769},  # way/1 != node/1
     "tags": {"tourism": "zoo", "leisure": "park", "name": "Bronx Zoo"}},
    {"type": "way", "id": 2, "center": {"lat": 40.7440, "lon": -74.0324},  # Hoboken, NJ
     "tags": {"leisure": "park", "name": "Hoboken Park"}},
    {"type": "node", "id": 3, "lat": 40.75, "lon": -73.99,
     "tags": {"tourism": "attraction"}},                               # no name
    {"type": "relation", "id": 4, "tags": {"leisure": "park", "name": "No Centre"}},
]


def test_build_attractions_dedupes_places_and_drops():
    rows, stats = P.build_attractions(_rec(ELEMENTS), PRECINCTS)
    assert sorted(r["osm_id"] for r in rows) == ["node/1", "way/1"]
    assert stats["returned"] == 6
    assert stats["dropped_duplicate_osm_id"] == 1
    assert stats["dropped_outside_nyc"] == 1
    assert stats["dropped_no_name_or_type"] == 1
    assert stats["dropped_no_coordinates"] == 1
    assert stats["kept"] == 2


def test_category_priority_and_wiki_flag():
    rows, _ = P.build_attractions(_rec(ELEMENTS), PRECINCTS)
    by_id = {r["osm_id"]: r for r in rows}
    assert by_id["way/1"]["category"] == "zoo"        # zoo beats park
    assert by_id["node/1"]["has_wiki"] is True
    assert by_id["way/1"]["has_wiki"] is False
    assert by_id["node/1"]["area_id"] == geo.find_area(40.7794, -73.9632, PRECINCTS)


def test_cache_is_reused(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(P, "_http_post_json",
                        lambda url, q: calls.append(q) or {"elements": ELEMENTS})
    f = str(tmp_path / "a.json")
    first = P.fetch_attractions(cache_file=f)
    second = P.fetch_attractions(cache_file=f)
    assert first["source"] == "live" and second["source"] == "cache"
    assert len(calls) == 1
    assert second["query"] == P.QUERY and "retrieved_utc" in second
    assert P.fetch_attractions(allow_live=False, cache_file=str(tmp_path / "x.json")) is None


def test_query_is_compact_and_uses_out_center():
    assert "out tags center;" in P.QUERY
    assert '["name"]' in P.QUERY and 'leisure"="park' in P.QUERY


def _row(osm_id, name, lat, lon, wiki=False, area="1", cat="museum"):
    return {"osm_id": osm_id, "name": name, "category": cat, "lat": lat, "lon": lon,
            "area_id": area, "has_wiki": wiki}


def test_merge_same_place_keeps_wiki_then_outline():
    rows = [
        _row("node/5", "MoMA", 40.7614, -73.9776),
        _row("way/9", "MoMA", 40.7615, -73.9777, wiki=True),        # ~15 m away, wiki
        _row("relation/2", "Duane Park", 40.7171, -74.0086, cat="park"),
        _row("node/3", "duane  park", 40.7172, -74.0087, cat="park"),  # name differs in case/spaces
    ]
    out, merged = P.merge_same_place(rows)
    assert merged == 2 and len(out) == 2
    ids = {r["osm_id"]: r for r in out}
    assert ids["way/9"]["merged_osm_ids"] == "node/5"          # wiki tag wins
    assert ids["relation/2"]["merged_osm_ids"] == "node/3"     # outline beats point


def test_merge_keeps_far_apart_or_other_precinct():
    rows = [
        _row("way/1", "Greenstreets", 40.70, -73.80, cat="park"),
        _row("way/2", "Greenstreets", 40.71, -73.80, cat="park"),            # ~1.1 km away
        _row("way/3", "Statue", 40.6892, -74.0445, area="1"),
        _row("way/4", "Statue", 40.6892, -74.0445, area="2"),                # other precinct
        _row("node/7", "Saint Patrick’s Cathedral", 40.7585, -73.9760),
        _row("node/8", "Saint Patrick's Cathedral", 40.7586, -73.9761),      # curly vs straight '
    ]
    out, merged = P.merge_same_place(rows)
    assert merged == 1 and len(out) == 5


def test_big_area_rule_merges_parks_but_not_galleries_or_generic_names():
    rows = [
        _row("node/1", "Great Kills Park", 40.545, -74.130, wiki=True, cat="park"),
        _row("relation/2", "Great Kills Park", 40.540, -74.115, cat="park"),   # ~1.4 km away
        _row("node/3", "Gladstone Gallery", 40.7490, -74.0060, cat="gallery"),
        _row("node/4", "Gladstone Gallery", 40.7470, -74.0040, cat="gallery"),  # ~280 m, both pins
        _row("way/5", "Greenstreets", 40.70, -73.80, cat="park"),
        _row("way/6", "Greenstreets", 40.71, -73.80, cat="park"),
    ]
    out, merged = P.merge_same_place(rows)
    assert merged == 1 and len(out) == 5
    kept = [r for r in out if r["name"] == "Great Kills Park"][0]
    assert kept["osm_id"] == "node/1" and kept["merged_osm_ids"] == "relation/2"  # wiki wins


def _hotel(hid, lat, lon, nightly):
    return {"hotel_id": hid, "name": hid, "lat": lat, "lon": lon, "area_id": "14",
            "nightly": nightly, "provider": "Site" if nightly else None}


def test_hotels_within_1km_counts_all_priced_and_affordable_separately():
    a = _row("node/1", "Times Square", 40.7580, -73.9855, cat="attraction")
    hotels = [
        _hotel("h1", 40.7590, -73.9850, 300.0),   # ~120 m, over budget
        _hotel("h2", 40.7600, -73.9860, 180.0),   # ~230 m, affordable
        _hotel("h3", 40.7570, -73.9840, None),    # ~170 m, no price for the dates
        _hotel("h4", 40.7700, -73.9855, 90.0),    # ~1.33 km, too far
    ]
    r = P.add_hotel_context([a], hotels, budget=250)[0]
    assert r["hotels_within_1km"] == 3            # unpriced hotels still count
    assert r["priced_within_1km"] == 2
    assert r["affordable_within_1km"] == 1
    assert r["cheapest_hotel_id"] == "h2" and r["cheapest_hotel_nightly"] == 180.0


def test_radius_uses_our_haversine_at_the_edge():
    a = _row("node/1", "A", 40.7580, -73.9855)
    just_in = _hotel("in", 40.7580 + 0.0089, -73.9855, 100.0)    # ~0.99 km north
    just_out = _hotel("out", 40.7580 + 0.0091, -73.9855, 100.0)  # ~1.01 km north
    r = P.add_hotel_context([a], [just_in, just_out])[0]
    assert geo.haversine_km(40.7580, -73.9855, just_in["lat"], just_in["lon"]) <= 1.0
    assert r["hotels_within_1km"] == 1 and r["cheapest_hotel_id"] == "in"


def test_no_hotels_nearby_leaves_cheapest_blank():
    a = _row("node/1", "Far Park", 40.55, -74.15, cat="park")
    r = P.add_hotel_context([a], [_hotel("h", 40.75, -73.98, 100.0)])[0]
    assert r["hotels_within_1km"] == 0 and r["cheapest_hotel_id"] == ""


def test_rank_by_hotels_breaks_ties_with_wiki_tag():
    rows = [
        dict(_row("node/1", "Playground", 40.7, -73.9, cat="park"), hotels_within_1km=5, affordable_within_1km=2),
        dict(_row("node/2", "The Met", 40.7, -73.9, wiki=True), hotels_within_1km=5, affordable_within_1km=0),
        dict(_row("node/3", "Busy Corner", 40.7, -73.9), hotels_within_1km=9, affordable_within_1km=0),
    ]
    assert [r["name"] for r in P.rank_by_hotels(rows)] == ["Busy Corner", "The Met", "Playground"]
