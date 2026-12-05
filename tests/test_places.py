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


def _ctx(osm_id, name, hotels, nightly, wiki=False, area="14"):
    return dict(_row(osm_id, name, 40.75, -73.98, wiki=wiki, area=area),
                hotels_within_1km=hotels, cheapest_hotel_nightly=nightly)


def test_score_parts_are_scaled_and_averaged():
    rows = P.score_attractions([
        _ctx("node/1", "Big Museum", 200, 100.0, wiki=True),   # most hotels, cheapest
        _ctx("node/2", "Mid Spot", 100, 300.0),                 # half the hotels, priciest
        _ctx("node/3", "Quiet Park", 0, ""),                    # no hotel nearby
    ])
    a, b, c = rows
    assert (a["score_wiki"], a["score_hotels"], a["score_price"], a["score"]) == (1.0, 1.0, 1.0, 1.0)
    assert (b["score_hotels"], b["score_price"]) == (0.5, 0.0)
    assert b["score"] == round(0.5 / 3, 4)
    assert (c["score_hotels"], c["score_price"], c["score"]) == (0.0, 0.0, 0.0)  # no hotel -> 0


def test_rank_attractions_tie_order():
    rows = P.score_attractions([
        _ctx("node/5", "B Gallery", 50, 200.0),
        _ctx("node/4", "A Gallery", 50, 200.0),
        _ctx("node/6", "Top", 100, 100.0, wiki=True),
    ])
    assert [r["name"] for r in P.rank_attractions(rows)] == ["Top", "A Gallery", "B Gallery"]


def test_add_incidents_and_precinct_116_warning():
    rows = [_row("node/1", "X", 40.7, -73.9, area="14"), _row("node/2", "Y", 40.6, -73.8, area="116")]
    out = P.add_incidents(rows, {"14": 812.666, "116": 3.0}, ["Precinct 116 opened on 2024-12-18."])
    assert out[0]["area_avg_incidents"] == 812.7 and out[0]["incident_warning"] == ""
    assert "116" in out[1]["incident_warning"]


def test_area_table_counts_median_and_no_budget_note():
    atts = [_row("node/1", "A", 0, 0, area="1"), _row("node/2", "B", 0, 0, wiki=True, area="1"),
            _row("node/3", "C", 0, 0, area="2")]
    hotels = [dict(_hotel("h1", 0, 0, 100.0), area_id="1"),
              dict(_hotel("h2", 0, 0, 200.0), area_id="1"),
              dict(_hotel("h3", 0, 0, 300.0), area_id="1"),     # over budget
              dict(_hotel("h4", 0, 0, None), area_id="2"),      # no price
              dict(_hotel("h5", 0, 0, 150.0), area_id="3")]
    rows = {r["area_id"]: r for r in P.area_table(atts, hotels, {"1": 500.0, "2": 100.0, "3": 300.0}, 250)}
    assert (rows["1"]["n_attractions"], rows["1"]["n_attractions_with_wiki"]) == (2, 1)
    assert rows["1"]["hotels_within_budget"] == 2 and rows["1"]["median_nightly_within_budget"] == 150.0
    assert rows["2"]["hotels_within_budget"] == 0 and rows["2"]["median_nightly_within_budget"] == ""
    assert rows["2"]["note"] == P.NO_BUDGET_NOTE
    # precinct 1: 0.4*1 + 0.3*1 + 0.3*0 = 0.7 ; precinct 2: 0.4*0.5 + 0 + 0.3*1 = 0.5
    assert rows["1"]["score"] == 0.7 and rows["2"]["score"] == 0.5


def test_rank_areas_ties_fewer_incidents_then_number():
    rows = P.area_table([], [], {"9": 300.0, "3": 300.0, "5": 100.0, "7": 500.0}, 250)
    ranked = P.rank_areas(rows, top=4)
    assert [r["area_id"] for r in ranked] == ["5", "3", "9", "7"]
    assert "_inc" not in ranked[0]


def test_get_places_shape_with_fake_data(monkeypatch):
    P._HOTEL_CTX.clear()
    atts = [dict(_row(f"node/{i}", f"Place {i}", 40.75 + i * 0.001, -73.98, wiki=i % 2 == 0,
                      area=str(1 + i % 6)), category="museum") for i in range(15)]
    monkeypatch.setattr(P, "load_attractions", lambda allow_live=False: (
        atts, {"kept": 15}, {"retrieved_utc": "2026-12-04T04:51:11+00:00"}))
    hotels = [dict(_hotel(f"h{i}", 40.752 + i * 0.002, -73.981, 100.0 + 40 * i), area_id=str(1 + i % 6))
              for i in range(8)]
    monkeypatch.setattr(P, "task4_hotels", lambda *a, **k: (hotels, {"oldest_cache_age": "1 d 2 h"}))
    monkeypatch.setattr(P, "month_incidents", lambda m: (
        {str(a): 100.0 * a for a in range(1, 8)}, ["7", "6", "5", "4", "3"], []))
    res = P.get_places(3, "2027-03-15", 3, 2, 250)
    assert len(res["top_attractions"]) == 10 and len(res["top_neighbourhoods"]) == 5
    assert [r["rank"] for r in res["top_attractions"]] == list(range(1, 11))
    assert all({"lat", "lon"} <= set(p) for p in res["map_points"]["attractions"])
    assert all(h["nightly_price"] <= 250 for h in res["map_points"]["hotels"])
    assert res["data_status"]["oldest_cache_age"] == "1 d 2 h"
    assert res["summary_evidence"]["hotels_within_budget"] == 4   # 100,140,180,220
    assert res["sources"] and "top_attractions" in res
    full = P.build_places(3, "2027-03-15", 3, 2, 250)
    assert len(full["all_attractions"]) == 15 and len(full["all_neighbourhoods"]) == 7


def test_get_places_rejects_bad_input():
    import pytest
    with pytest.raises(ValueError):
        P.get_places(13, "2027-03-15", 3, 2, 250)


def _fake_result():
    return {"top_attractions": [{"rank": 1, "name": "Bryant Park", "category": "park", "area_id": "14",
                                 "has_wiki": True, "hotels_within_1km": 270, "affordable_within_1km": 31,
                                 "cheapest_hotel_name": "Americana Inn", "cheapest_hotel_nightly": 139.0,
                                 "area_avg_incidents": 1177.0, "incident_warning": ""}],
            "top_neighbourhoods": [{"rank": 1, "area_id": "5", "n_attractions": 75, "avg_incidents": 394.7,
                                    "hotels_within_budget": 22, "median_nightly_within_budget": 186.0,
                                    "note": "", "incident_warning": ""}],
            "summary_evidence": {"month": 3, "check_in": "2027-03-15", "nights": 3, "guests": 2,
                                 "budget_per_night": 250.0, "currency": "USD"}}


def _llm(texts):
    calls = []
    def fake(system, user):
        calls.append(user)
        return {"text": texts[min(len(calls), len(texts)) - 1], "model": "fake", "source": "cache"}
    return fake, calls


GOOD = ("Bryant Park has 270 hotels within 1 km, the cheapest being Americana Inn at $139. "
        "Precinct 5 has 75 attractions and 22 hotels within budget at a median of $186. "
        "Reported incident counts do not measure personal risk.")


def test_summary_verified_when_numbers_match():
    fake, calls = _llm([GOOD])
    out = P.summarize_places(_fake_result(), llm=fake)
    assert out["summary_status"] == "verified" and out["summary"] == GOOD and out["attempts"] == 1


def test_summary_made_up_number_is_retried_then_table_only():
    fake, calls = _llm([GOOD.replace("270", "300")])
    out = P.summarize_places(_fake_result(), llm=fake)
    assert out["summary"] is None and out["summary_status"] == "table_only"
    assert out["attempts"] == 3 and "number check" in calls[1]


def test_summary_rejects_safe_wording_then_accepts_fix():
    fake, calls = _llm([GOOD + " Precinct 5 is very safe.", GOOD])
    out = P.summarize_places(_fake_result(), llm=fake)
    assert out["checks"][0]["banned_words"] == ["safe"]
    assert out["summary_status"] == "verified" and out["attempts"] == 2


def test_run_t8_writes_four_files_and_marks_top(monkeypatch, tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("run_t8", os.path.join(ROOT, "scripts", "run_t8.py"))
    run_t8 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run_t8)
    P._HOTEL_CTX.clear()
    atts = [dict(_row(f"node/{i}", f"Place {i}", 40.75 + i * 0.001, -73.98, wiki=i % 2 == 0,
                      area=str(1 + i % 6)), category="museum") for i in range(15)]
    monkeypatch.setattr(P, "load_attractions", lambda allow_live=False: (
        atts, {"kept": 15}, {"retrieved_utc": "2026-12-04T04:51:11+00:00"}))
    hotels = [dict(_hotel(f"h{i}", 40.752 + i * 0.002, -73.981, 100.0 + 40 * i), area_id=str(1 + i % 6))
              for i in range(8)]
    monkeypatch.setattr(P, "task4_hotels", lambda *a, **k: (hotels, {"oldest_cache_age": "1 d"}))
    monkeypatch.setattr(P, "month_incidents", lambda m: ({str(a): 100.0 * a for a in range(1, 8)}, [], []))
    monkeypatch.setattr(P, "summarize_places", lambda res: {
        "summary": None, "summary_status": "table_only", "reason": "numbers not in the data: 999",
        "attempts": 3})
    full = P.build_places(7, "2027-03-15", 3, 2, 250)
    top = P.get_places(7, "2027-03-15", 3, 2, 250, include_summary=True)
    paths = run_t8.write_month(full, top, folder=str(tmp_path))
    assert [os.path.basename(p) for p in paths] == [
        "t8_attractions_07.csv", "t8_neighbourhoods_07.csv", "t8_summary_07.md", "t8_llm_07.json"]
    import csv
    attrs = list(csv.DictReader(open(paths[0])))
    areas = list(csv.DictReader(open(paths[1])))
    assert len(attrs) == 15 and sum(r["top10"] == "True" for r in attrs) == 10
    assert len(areas) == 7 and sum(r["top5"] == "True" for r in areas) == 5
    md = open(paths[2]).read()
    assert "failed the number check" in md and "999" in md
    assert "saved prices for check-in 2027-03-15" in md and "OpenStreetMap" in md
