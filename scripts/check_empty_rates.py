"""Re-check hotels that had NO rates for the main search, on a nearer date.

Usage: python3 scripts/check_empty_rates.py --orig-check-in 2027-03-15 --nights 3 --guests 2 --check-in 2027-01-12 --top 40
Picks the `top` empty hotels with the most reviews (the ones most likely to be on
booking sites), asks Xotelo for the new date, caches each reply, and prints a summary.
"""
import argparse, glob, json, os, sys
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_xotelo import get, CACHE

ap = argparse.ArgumentParser()
ap.add_argument("--orig-check-in", required=True)
ap.add_argument("--check-in", required=True)
ap.add_argument("--nights", type=int, default=3)
ap.add_argument("--guests", type=int, default=2)
ap.add_argument("--top", type=int, default=40)
a = ap.parse_args()

print("Reading saved hotel list...", flush=True)
hotels = {}
for f in glob.glob(os.path.join(CACHE, "list_*.json")):
    for h in json.load(open(f))["response"]["result"]["list"]:
        hotels[h["key"]] = h
o_in = date.fromisoformat(a.orig_check_in); o_out = o_in + timedelta(days=a.nights)
empty = []
print(f"Checking {len(hotels)} saved price files for empty ones...", flush=True)
for i, (key, h) in enumerate(hotels.items(), 1):
    if i % 100 == 0:
        print(f"  {i}/{len(hotels)}", flush=True)
    p = os.path.join(CACHE, f"rates_{key}_{o_in}_{o_out}_a{a.guests}.json")
    if os.path.exists(p) and not json.load(open(p))["response"]["result"]["rates"]:
        empty.append(h)
empty.sort(key=lambda h: -((h.get("review_summary") or {}).get("count") or 0))
sample = empty[:a.top]
print(f"{len(empty)} empty; re-checking the top {len(sample)} on the new date...", flush=True)
n_in = date.fromisoformat(a.check_in); n_out = n_in + timedelta(days=a.nights)
got = 0
for h in sample:
    body = get("rates", {"hotel_key": h["key"], "chk_in": n_in.isoformat(),
                         "chk_out": n_out.isoformat(), "adults": a.guests},
               f"rates_{h['key']}_{n_in}_{n_out}_a{a.guests}.json")
    rates = ((body or {}).get("result") or {}).get("rates") or []
    got += bool(rates)
    print(f"{'PRICED' if rates else 'empty '}  {h['name']}", flush=True)
print(f"\n{got} of {len(sample)} previously-empty hotels have prices for {n_in}.")
