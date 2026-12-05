"""Regenerate Task 4 outputs (Member 2).

Usage (from the SafeStay folder):
    python3 scripts/run_t4.py --check-in 2027-03-15 --nights 3 --guests 2 --budget 250 --month 3

Writes outputs/t4_hotels.csv, outputs/t4_nearby.csv and outputs/t4_search_summary.json.
Uses cached prices only (add --live to fetch requests that are not cached).
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import hotels as H

ap = argparse.ArgumentParser()
ap.add_argument("--check-in", default="2027-03-15")
ap.add_argument("--nights", type=int, default=3)
ap.add_argument("--guests", type=int, default=2)
ap.add_argument("--budget", type=float, default=250)
ap.add_argument("--month", type=int, default=3)
ap.add_argument("--live", action="store_true")
a = ap.parse_args()

r = H.search_hotels(a.check_in, a.nights, a.guests, a.budget, a.month, allow_live=a.live)
H.write_t4_hotels(os.path.join(H.OUTPUTS, "t4_hotels.csv"), a.check_in, a.nights, a.guests, a.budget)

# Nearby alternatives for at least two hotels: answer (a), answer (b), and the
# cheapest in-budget hotel inside a top-5 precinct (if different).
picks = []
for h in [r["answer_a"], r["answer_b"]] + [x for x in r["hotels"] if x["area_id"] in r["top5_areas"]][:1]:
    if h and h["hotel_id"] not in picks:
        picks.append(h["hotel_id"])
n = H.write_t4_nearby(os.path.join(H.OUTPUTS, "t4_nearby.csv"), picks, a.check_in, a.nights, a.guests)

summary = {k: r[k] for k in ["request", "answer_a", "answer_b", "message", "how_we_pick",
                             "top5_areas", "top5_note", "data_quality_warnings", "sources", "data_status", "filter_stats"]}
summary["nearby_selected_hotels"] = picks
summary["nearby_rows"] = n
json.dump(summary, open(os.path.join(H.OUTPUTS, "t4_search_summary.json"), "w"), indent=1)
print(json.dumps(r["filter_stats"], indent=1))
print("(a)", r["answer_a"] and (r["answer_a"]["name"], r["answer_a"]["nightly_price"]))
print("(b)", r["answer_b"] and (r["answer_b"]["name"], r["answer_b"]["nightly_price"]))
print("top 5 excluded:", r["top5_areas"], "-", r["top5_note"])
print("nearby for", picks, "->", n, "rows")
