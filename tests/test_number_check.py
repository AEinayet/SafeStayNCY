import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import number_check as nc

ROWS = [
    {"area_id": "14", "neighbourhood": "Precinct 14", "avg_incidents": 812.67,
     "avg_persons_incidents": 201.33, "city_share_pct": 2.41, "seasonal_ratio": 1.12},
    {"area_id": "75", "neighbourhood": "Precinct 75", "avg_incidents": 690.0,
     "avg_persons_incidents": 255.0, "city_share_pct": 2.05, "seasonal_ratio": 0.98},
]
FACTS = {"month": 7, "years": "2022-2024", "check_in": "2027-03-12", "nights": 2}


def test_rounding_rule():
    assert nc.check("Precinct 14 averaged 812.67 reported incidents.", ROWS, FACTS)["ok"]
    assert nc.check("Precinct 14 averaged 812.7 reported incidents.", ROWS, FACTS)["ok"]
    assert nc.check("Precinct 14 averaged 813 reported incidents.", ROWS, FACTS)["ok"]
    assert not nc.check("Precinct 14 averaged 812.6 reported incidents.", ROWS, FACTS)["ok"]
    assert not nc.check("Precinct 14 averaged 900 reported incidents.", ROWS, FACTS)["ok"]


def test_percent_money_thousands():
    assert nc.check("Precinct 14 holds 2.4% of the city total.", ROWS, FACTS)["ok"]
    rows = [{"hotel_id": "h1", "name": "Hotel Alpha", "nightly": 1234.5}]
    assert nc.check("Hotel Alpha costs $1,234.50 a night.", rows, FACTS)["ok"]
    assert not nc.check("Hotel Alpha costs $1,300 a night.", rows, FACTS)["ok"]


def test_dates_and_facts():
    assert nc.check("Check-in is March 12, 2027 for 2 nights.", ROWS, FACTS)["ok"]
    assert nc.check("Check-in 2027-03-12.", ROWS, FACTS)["ok"]
    r = nc.check("Check-in is March 13, 2027.", ROWS, FACTS)
    assert not r["ok"] and r["bad_dates"]


def test_unicode_hyphens_and_spaces():
    # gpt-oss writes non-breaking hyphens and narrow no-break spaces
    text = "Stay 2027‑03‑12 for 2 nights in Precinct 14 (812.67 avg)."
    assert nc.check(text, ROWS, FACTS)["ok"]


def test_years_and_structural_and_names():
    assert nc.check("The top 5 precincts over 2022-2024 per gpt-oss-120b data.", ROWS, FACTS)["ok"]
    # precinct ids themselves are not numbers to check
    assert nc.check("Precinct 75 and Precinct 14 lead.", ROWS, FACTS)["ok"]


def test_misattribution_detected():
    r = nc.check("Precinct 75 averaged 812.67 incidents.", ROWS, FACTS)
    assert not r["ok"] and r["misattributed"][0]["number"] == "812.67"
    r = nc.check("Precinct 14 had 812.67 and Precinct 75 had 690.", ROWS, FACTS)
    assert r["ok"], r


def test_checked_generate_retries_then_fails_closed():
    answers = iter(["Precinct 14 had 999 incidents.", "Precinct 14 had 812.67 incidents."])
    out = nc.checked_generate(lambda fb: next(answers), ROWS, FACTS)
    assert out["ok"] and out["attempts"] == 2
    out = nc.checked_generate(lambda fb: "Precinct 14 had 999.", ROWS, FACTS, max_attempts=2)
    assert not out["ok"] and out["text"] is None


def test_same_name_in_two_rows_uses_either_row():
    rows = [{"name": "Le Carrousel", "lat": 40.75},
            {"name": "Le Carrousel", "cheapest_hotel_nightly": 139.0, "area_avg_incidents": 1289.7}]
    res = nc.check("Le Carrousel has a hotel from $139.0 a night and 1289.7 reported incidents.", rows)
    assert res["ok"], res


def test_zero_count_next_to_a_hotel_is_not_misattributed():
    rows = [{"hotel_name": "West Side YMCA", "nightly_price": 120.0}, {"cheaper_nearby_count": 0}]
    res = nc.check("West Side YMCA costs $120 a night. There are 0 cheaper hotels within 2 km of West Side YMCA.", rows)
    assert res["ok"], res


def test_nested_rows_are_entities():
    rows = [{"name": "Pod Times Square", "nightly_price": 245.0},
            {"role": "cheaper hotels within 2 km", "count": 2,
             "hotels": [{"name": "West Side YMCA", "nightly_price": 130.0, "distance_km": 1.733},
                        {"name": "Ace Hotel New York", "nightly_price": 174.0, "distance_km": 1.473}]}]
    ok = nc.check("Pod Times Square is $245.0. West Side YMCA is $130.0, 1.733 km away. "
                  "Ace Hotel New York is $174.0, 1.473 km away.", rows)
    assert ok["ok"], ok
    bad = nc.check("Pod Times Square is $174.0 a night.", rows)
    assert bad["misattributed"], bad
