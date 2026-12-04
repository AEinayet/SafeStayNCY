"""Fetch NYC hotels + rates from Xotelo and cache every response (Member 2, Task 4).

Usage (from the SafeStay folder):
    python scripts/fetch_xotelo.py --check-in 2027-03-15 --nights 3 --guests 2 --hotels 60

Standard library only. Waits >= 1 s between calls. Never overwrites a cached
response for different dates/guests (they are part of the cache file name).
"""
import argparse, json, os, ssl, time, urllib.parse, urllib.request

try:  # macOS python.org builds lack system CA certs; certifi supplies them
    import certifi
    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CTX = ssl.create_default_context()
from datetime import date, datetime, timedelta, timezone

BASE = "https://data.xotelo.com/api"
LOCATION_KEY = "g60763"  # New York City (Appendix A)
CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "cache", "xotelo")
UA = "SafeStay-CS4371-student-project/1.0"
_last_call = [0.0]


def get(endpoint, params, cache_name):
    path = os.path.join(CACHE, cache_name)
    if os.path.exists(path):
        print("  cached:", cache_name)
        return json.load(open(path))["response"]
    wait = 1.1 - (time.time() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    url = f"{BASE}/{endpoint}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    _last_call[0] = time.time()
    with urllib.request.urlopen(req, timeout=30, context=SSL_CTX) as r:
        body = json.load(r)
    os.makedirs(CACHE, exist_ok=True)
    json.dump({"endpoint": endpoint, "params": params, "url": url,
               "retrieved_utc": datetime.now(timezone.utc).isoformat(),
               "response": body}, open(path, "w"), indent=1)
    print("  live:  ", cache_name)
    return body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-in", required=True)
    ap.add_argument("--nights", type=int, required=True)
    ap.add_argument("--guests", type=int, default=2)
    ap.add_argument("--hotels", type=int, default=60)
    a = ap.parse_args()
    chk_in = date.fromisoformat(a.check_in)
    chk_out = chk_in + timedelta(days=a.nights)

    hotels, offset = [], 0
    while len(hotels) < a.hotels:
        print(f"list offset={offset}")
        body = get("list", {"location_key": LOCATION_KEY, "offset": offset, "limit": 30,
                            "sort": "best_value"},
                   f"list_{LOCATION_KEY}_off{offset}_lim30.json")
        page = ((body or {}).get("result") or {}).get("list") or []
        if not page:
            break
        hotels += page
        offset += 30
    hotels = hotels[:a.hotels]
    print(f"{len(hotels)} hotels listed")

    for i, h in enumerate(hotels, 1):
        key = h.get("key")
        print(f"[{i}/{len(hotels)}] {h.get('name')}")
        try:
            get("rates", {"hotel_key": key, "chk_in": chk_in.isoformat(),
                          "chk_out": chk_out.isoformat(), "adults": a.guests},
                f"rates_{key}_{chk_in}_{chk_out}_a{a.guests}.json")
        except Exception as e:  # keep going; missing rates stay explicit
            print("  ERROR:", e)
    print("Done. Cache folder:", CACHE)


if __name__ == "__main__":
    main()
