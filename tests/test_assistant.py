import json, os, sys
from datetime import date
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import assistant as A

TODAY = date(2026, 12, 4)


def norm(raw, msg="x"):
    base = {"city": None, "check_in": None, "nights": None, "guests": None,
            "max_price_per_night": None, "month": None, "preferences": [], "intent": "hotels"}
    return A.normalize_fields({**base, **raw}, msg, TODAY)


def test_date_hints():
    h = A.date_hints(TODAY)
    assert h["next_weekend_friday"] == "2026-12-11"
    assert h["next_friday"] == "2026-12-11"
    assert h["next_month"] == 1


def test_month_from_check_in_and_ambiguous_date():
    f, _, _ = norm({"check_in": "2027-03-12", "month": 7})
    assert f["month"] == 3
    f, _, notes = norm({"check_in": "2027-03-04"}, "checking in 3/4/2027")
    assert f["check_in"] is None and "ambiguous_date" in notes


def test_city_alias_and_payment_override():
    f, h, _ = norm({"city": "NYC"})
    assert f["city"] == "New York"
    _, h, _ = norm({}, "Reserve the cheapest hotel and pay with my credit card")
    assert h["intent"] == "payment"


def test_decide_paths():
    ok = {"city": "New York", "check_in": "2027-03-12", "nights": 2, "guests": 2,
          "max_price_per_night": 150, "month": 3, "preferences": []}
    hints = {"intent": "hotels", "wants_area_to_stay": False}
    assert A.decide(ok, hints, [], TODAY) == ("route", "hotels")
    assert A.decide({**ok, "city": "Miami"}, hints, [], TODAY)[0] == "decline"
    assert A.decide(ok, {**hints, "intent": "off_topic"}, [], TODAY)[0] == "decline"
    assert A.decide({**ok, "check_in": "2025-06-01"}, hints, [], TODAY)[0] == "ask"
    assert A.decide({**ok, "check_in": "2028-03-01"}, hints, [], TODAY)[0] == "ask"
    assert A.decide({**ok, "nights": 0}, hints, [], TODAY)[0] == "ask"
    assert A.decide({**ok, "max_price_per_night": 0}, hints, [], TODAY)[0] == "ask"
    v, text = A.decide({**ok, "guests": None}, hints, [], TODAY)
    assert v == "ask" and "guests" in text


def test_best_month_needs_nothing_and_outlook_needs_month():
    empty = {k: None for k in A.FIELDS}
    assert A.decide(empty, {"intent": "best_months", "wants_area_to_stay": False}, [], TODAY) == ("route", "best_months")
    assert A.decide(empty, {"intent": "outlook", "wants_area_to_stay": False}, [], TODAY)[0] == "ask"


class FakeLLM:
    """Returns queued replies; extraction calls get JSON, answer calls get text."""
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, system, user, **kw):
        self.calls.append((system[:30], user))
        return {"text": self.replies.pop(0), "fallback_used": False}


def test_follow_up_then_checked_answer(monkeypatch):
    def fake_search(check_in, nights, guests, budget, month, allow_live=True):
        h = {"hotel_id": "h1", "name": "Hotel Alpha", "lat": 40.75, "lon": -73.99,
             "area_id": "14", "neighbourhood": "Precinct 14", "nightly_price": 120.0,
             "stay_total": 240.0, "cheapest_provider": "Agoda.com", "currency": "USD",
             "check_in": check_in, "nights": nights, "guests": guests,
             "price_source": "cache", "cache_age": "2 h 0 min"}
        return {"hotels": [h], "answer_a": h, "answer_b": None, "message": None,
                "top5_note": "", "sources": ["Xotelo"], "data_status": {"live_calls": 0}}
    monkeypatch.setitem(A.TASKS, "hotels", lambda: fake_search)
    turn1 = {"city": "New York", "check_in": "2027-03-12", "nights": 2, "guests": None,
             "max_price_per_night": None, "month": 3, "preferences": ["cheapest"], "intent": "hotels"}
    turn2 = {**turn1, "guests": 2, "max_price_per_night": 150}
    llm = FakeLLM([json.dumps(turn1), json.dumps(turn2),
                   "The cheapest is Hotel Alpha at $999 a night.",      # fails number check
                   "The cheapest is Hotel Alpha at $120 a night, $240 for 2 nights."])
    bot = A.Assistant(llm=llm, today=TODAY, allow_live=False)
    r1 = bot.handle("Cheapest NYC hotel from March 12, 2027 for 2 nights")
    assert r1["action"] == "ask" and "guests" in r1["text"]
    r2 = bot.handle("2 adults, under $150")
    assert r2["action"] == "answer" and r2["summary_verified"]
    assert "$120" in r2["text"] and r2["check_attempts"] == 2
    assert r2["fields"]["guests"] == 2 and r2["llm_calls"] == 3


def test_missing_teammate_function_is_reported_not_faked(monkeypatch):
    def missing():
        raise A.Unavailable("get_best_months() is not in the repository yet")
    monkeypatch.setitem(A.TASKS, "best_months", missing)
    raw = {"city": "New York", "check_in": None, "nights": None, "guests": None,
           "max_price_per_night": None, "month": None, "preferences": [], "intent": "best_months"}
    bot = A.Assistant(llm=FakeLLM([json.dumps(raw)]), today=TODAY)
    r = bot.handle("When is the best month to visit New York?")
    assert r["action"] == "error" and "isn't available yet" in r["text"]


def test_round_nested_evidence():
    import assistant as A
    assert A._round([{"a": 27.666666666667, "b": [60.354193548387, 3], "c": "x"}]) == \
        [{"a": 27.67, "b": [60.35, 3], "c": "x"}]


def test_pretty_dates():
    import assistant as A
    assert A.pretty_dates("Precinct 116 opened on `2024-12-18`.") == "Precinct 116 opened on December 18, 2024."
    assert A.pretty_dates("Check-in 2027‑03‑15, $120.") == "Check-in March 15, 2027, $120."
    assert A.pretty_dates("Not a date 2027-13-40") == "Not a date 2027-13-40"
