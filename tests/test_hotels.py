"""Tests for src/hotels.py. They use a temporary cache folder and a fake API,
so they never call Xotelo."""
import json, os, sys
from datetime import datetime, timezone
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import hotels as H

T = "2026-12-01T00:00:00+00:00"
# (id, name, lat, lon) - first five are in Manhattan precincts, last is Hoboken NJ
HOTELS = [
    ("g60763-d1", "Cheap Midtown", 40.7580, -73.9855),    # precinct 18 (stub top 5)
    ("g60763-d2", "UWS Inn", 40.7880, -73.9750),          # precinct 24
    ("g60763-d3", "Pricey UWS", 40.7860, -73.9770),       # precinct 24, over budget
    ("g60763-d4", "No Price Hotel", 40.7870, -73.9760),   # empty rates
    ("g60763-d5", "Far Away", 40.6782, -73.9442),         # Brooklyn, > 2 km
    ("g60763-d6", "Hoboken Hotel", 40.7440, -74.0324),    # outside NYC
]
RATES = {"g60763-d1": [100, 90], "g60763-d2": [150], "g60763-d3": [400],
         "g60763-d4": [], "g60763-d5": [120], "g60763-d6": [50]}


def _rec(endpoint, params, response):
    return {"endpoint": endpoint, "params": params, "url": "x", "retrieved_utc": T,
            "response": response}


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(H, "MIN_GAP_S", 0)
    monkeypatch.setattr(H, "_http_get_json", lambda url: pytest.fail("unexpected live call"))
    page = [{"key": k, "name": n, "geo": {"latitude": la, "longitude": lo}} for k, n, la, lo in HOTELS]
    for off, lst in [(0, page), (30, [])]:
        json.dump(_rec("list", {}, {"result": {"list": lst}}),
                  open(tmp_path / f"list_g60763_off{off}_lim30.json", "w"))
    for k, rates in RATES.items():
        r = [{"name": f"Site{i}", "code": f"S{i}", "rate": v, "tax": None} for i, v in enumerate(rates)]
        json.dump(_rec("rates", {}, {"error": None, "result": {"currency": "USD", "rates": r}}),
                  open(tmp_path / f"rates_{k}_2027-03-15_2027-03-18_a2.json", "w"))
    return tmp_path


def test_answers_a_and_b(cache, monkeypatch):
    monkeypatch.setattr(H, "_top5_areas", lambda m: (list(H.STUB_TOP5), "STUB: test", []))
    r = H.search_hotels("2027-03-15", 3, 2, 200, 3)
    ids = [h["hotel_id"] for h in r["hotels"]]
    assert ids == ["g60763-d1", "g60763-d5", "g60763-d2"]      # cheapest first
    assert r["answer_a"]["hotel_id"] == "g60763-d1"
    assert r["answer_a"]["nightly_price"] == 90                # cheapest site
    assert r["answer_a"]["stay_total"] == 270                  # 90 x 3 nights
    assert r["answer_b"]["hotel_id"] == "g60763-d5"            # d1 is in a top-5 precinct
    assert "STUB" in r["top5_note"]


def test_top5_uses_member1_outlook():
    pytest.importorskip("pandas")
    pytest.importorskip("pyarrow")
    ids, note, warnings = H._top5_areas(7)
    assert not note.startswith("STUB"), note
    assert len(ids) == 5 and all(isinstance(a, str) and a.isdigit() for a in ids)
    assert any("116" in w for w in warnings)        # precinct 116 caveat is passed on


def test_warnings_reach_search_result(cache, monkeypatch):
    monkeypatch.setattr(H, "_top5_areas", lambda m: (["1", "2", "3", "4", "5"], "test", ["Precinct 116 note"]))
    r = H.search_hotels("2027-03-15", 3, 2, 200, 3)
    assert r["data_quality_warnings"] == ["Precinct 116 note"]


def test_hidden_hotels_not_listed(cache):
    r = H.search_hotels("2027-03-15", 3, 2, 1000, 3)
    ids = {h["hotel_id"] for h in r["hotels"]}
    assert "g60763-d6" not in ids   # outside NYC even though cheapest
    assert "g60763-d4" not in ids   # no price for these dates
    st = r["filter_stats"]          # counts kept for the report only
    assert (st["outside_precincts"], st["no_price"], st["safestay_hotels"]) == (1, 1, 4)


def test_no_match_message(cache):
    r = H.search_hotels("2027-03-15", 3, 2, 50, 3)
    assert r["hotels"] == [] and r["answer_a"] is None and r["answer_b"] is None
    assert r["message"].startswith("No SafeStay hotels match")


def test_never_borrows_other_dates(cache):
    # Nothing cached for these dates and live calls are off -> no prices at all
    r = H.search_hotels("2027-04-01", 3, 2, 1000, 4, allow_live=False)
    assert r["hotels"] == [] and r["filter_stats"]["not_checked"] == 5


def test_unknown_area_never_outside(cache, monkeypatch):
    monkeypatch.setattr(H, "_top5_areas", lambda m: (["24", "18", "67", "1", "2"], "test"))
    r = H.search_hotels("2027-03-15", 3, 2, 1000, 3)
    assert r["answer_b"]["hotel_id"] == "g60763-d5"   # Brooklyn, not Hoboken ($50)


def test_live_call_is_cached(cache, monkeypatch):
    calls = []
    def fake(url):
        calls.append(url)
        return {"error": None, "result": {"currency": "USD",
                "rates": [{"name": "Booking.com", "rate": 77, "tax": None}]}}
    monkeypatch.setattr(H, "_http_get_json", fake)
    r = H.search_hotels("2027-05-01", 2, 2, 1000, 5, max_live=2)
    assert len(calls) == 2 and r["data_status"]["live_calls"] == 2
    saved = json.load(open(cache / "rates_g60763-d1_2027-05-01_2027-05-03_a2.json"))
    assert saved["retrieved_utc"] and saved["params"]["chk_in"] == "2027-05-01"
    H.search_hotels("2027-05-01", 2, 2, 1000, 5, max_live=2)   # 2nd time: d1, d2 from cache
    assert len(calls) == 4                                       # only 2 new hotels fetched


def test_api_failure_falls_back_to_cache(cache, monkeypatch):
    def boom(url):
        raise OSError("network down")
    monkeypatch.setattr(H, "_http_get_json", boom)
    monkeypatch.setattr(H, "_rates_name", lambda k, i, o, g:
                        "missing.json" if k == "g60763-d2" else f"rates_{k}_{i}_{o}_a{g}.json")
    r = H.search_hotels("2027-03-15", 3, 2, 1000, 3)
    assert r["data_status"]["live_prices_ok"] is False
    assert "failed" in r["message"] and "old" in r["message"]
    assert r["answer_a"]["hotel_id"] == "g60763-d1"   # cached prices still used


def test_nearby(cache):
    r = H.nearby_hotels("g60763-d2", "2027-03-15", 3, 2)
    ids = [h["hotel_id"] for h in r["hotels"]]
    assert ids == ["g60763-d3"]          # within 2 km, priced; not itself, not d4, not d5
    assert r["hotels"][0]["distance_km"] <= 2
    r = H.nearby_hotels("g60763-d2", "2027-03-15", 3, 2, budget=200)
    assert r["hotels"] == [] and r["message"]


def test_browse_hotels(cache):
    ids = {h["hotel_id"] for h in H.browse_hotels()}
    assert ids == {"g60763-d1", "g60763-d2", "g60763-d3", "g60763-d4", "g60763-d5"}


def test_age_text():
    now = datetime(2026, 12, 2, 3, 5, tzinfo=timezone.utc)
    assert H.age_text(T, now) == "1 d 3 h"
