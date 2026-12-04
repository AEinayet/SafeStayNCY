"""Task 8 step 2: count Task 4 hotels within 1 km of every attraction (Member 2).

Usage (from the SafeStay folder):
    python3 scripts/run_t8_hotels.py --check-in 2027-03-15 --nights 3 --guests 2 --budget 250

Uses cached data only. Writes:
  data/processed/attraction_hotels.csv   every attraction with its hotel counts
  outputs/t8_top10_by_hotels.csv         the 10 attractions with most hotels within 1 km
"""
import argparse, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import places as P

ap = argparse.ArgumentParser()
ap.add_argument("--check-in", default="2027-03-15")
ap.add_argument("--nights", type=int, default=3)
ap.add_argument("--guests", type=int, default=2)
ap.add_argument("--budget", type=float, default=P.DEFAULT_BUDGET)
a = ap.parse_args()

attractions, stats, meta = P.load_attractions(allow_live=False)
hotels = P.task4_hotels(a.check_in, a.nights, a.guests)
rows = P.add_hotel_context(attractions, hotels, a.budget)
priced = sum(1 for h in hotels if h["nightly"] is not None)
print(f"{len(attractions)} attractions, {len(hotels)} in-precinct hotels "
      f"({priced} priced for {a.check_in}, {a.nights} nights, {a.guests} guests)")
print("Attractions with at least one hotel within 1 km:",
      sum(1 for r in rows if r["hotels_within_1km"]))
ctx = (a.check_in, a.nights, a.guests)
P.write_hotel_context_csv(os.path.join(ROOT, "data", "processed", "attraction_hotels.csv"),
                          sorted(rows, key=lambda r: (r["category"], r["name"], r["osm_id"])), *ctx)
top = P.rank_by_hotels(rows)
print("Saved", P.write_hotel_context_csv(os.path.join(ROOT, "outputs", "t8_top10_by_hotels.csv"), top, *ctx))
for i, r in enumerate(top, 1):
    print(f"{i:2}. {r['name']} ({r['category']}, Precinct {r['area_id']}): "
          f"{r['hotels_within_1km']} hotels, {r['affordable_within_1km']} under ${a.budget:.0f}, "
          f"cheapest {r['cheapest_hotel_name']} ${r['cheapest_hotel_nightly']}")
