"""Task 8 outputs for several months (Member 2).

Usage (from the SafeStayNCY folder; needs GROQ_API_KEY in .env for the summary):
    python3 scripts/run_t8.py --months 3 7 12 --check-in 2027-03-15 --nights 3 --guests 2 --budget 250

For each month writes, in outputs/:
  t8_attractions_MM.csv     all attractions, ranked (top10 column marks the top 10)
  t8_neighbourhoods_MM.csv  all 78 precincts, ranked (top5 column marks the top 5)
  t8_summary_MM.md          request, sources, scoring rules, top tables, verified summary
  t8_llm_MM.json            full prompts, every LLM attempt and its number check
Uses saved OpenStreetMap and Xotelo data only. LLM replies are cached by llm_client.
"""
import argparse
import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "src")):
    if p not in sys.path:
        sys.path.insert(0, p)
import places as P  # noqa: E402

OUTPUTS = os.path.join(ROOT, "outputs")
REQUEST_COLS = ["month", "check_in", "nights", "guests", "budget_per_night", "currency"]
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]


def _write_csv(path, rows, cols):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _cols(base, extra):
    """base columns, then request columns not already there, then extra."""
    return base + [c for c in REQUEST_COLS if c not in base] + extra


def _md_table(rows, cols, heads):
    out = ["| " + " | ".join(heads) + " |", "|" + "---|" * len(heads)]
    for r in rows:
        out.append("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")
    return "\n".join(out)


def write_month(full, top, folder=OUTPUTS):
    """Write the four files for one month. full = build_places(), top = get_places(
    include_summary=True). Returns the list of paths written."""
    os.makedirs(folder, exist_ok=True)
    req = full["request"]
    mm = f"{req['month']:02d}"
    paths = [os.path.join(folder, f"t8_{n}_{mm}.{e}") for n, e in
             (("attractions", "csv"), ("neighbourhoods", "csv"), ("summary", "md"), ("llm", "json"))]

    attrs = [{**r, **req, "top10": r["rank"] <= 10} for r in full["all_attractions"]]
    _write_csv(paths[0], attrs, _cols(P.ATTRACTION_COLS, ["top10"]))
    areas = [{**r, **req, "top5": r["rank"] <= 5} for r in full["all_neighbourhoods"]]
    _write_csv(paths[1], areas, _cols(P.AREA_COLS, ["top5"]))

    llm = top.get("llm_summary") or {}
    ev, ds = top["summary_evidence"], top["data_status"]
    month_name = MONTH_NAMES[req["month"] - 1]
    lines = [f"# Task 8: places to visit and precincts to stay, {month_name} (month {mm})", "",
             "## Request",
             f"- Month for reported incidents: {month_name}",
             f"- Hotel prices: check-in {req['check_in']}, {req['nights']} nights, "
             f"{req['guests']} guests, budget ${req['budget_per_night']:.0f} a night (USD, before taxes and fees)"]
    if not str(req["check_in"])[5:7] == mm:
        lines.append(f"- Note: hotel columns use the saved prices for check-in {req['check_in']}, "
                     f"not {month_name} dates. Only the incident numbers change with the month.")
    lines += ["", "## Data and sources"]
    lines += [f"- {s}" for s in top["sources"]]
    lines += [f"- Attractions retrieved (UTC): {ds.get('attractions_retrieved_utc')}",
              f"- Hotel prices: {ds.get('price_source')}, retrieved {ds.get('oldest_price_retrieved_utc')} "
              f"to {ds.get('newest_price_retrieved_utc')} (oldest cache age {ds.get('oldest_cache_age')})",
              f"- {ev['attractions_in_nyc']} attractions in NYC precincts ({ev['attractions_with_wiki']} with a "
              f"Wikipedia/Wikidata tag); {ev['hotels_in_nyc']} hotels in NYC precincts, "
              f"{ev['hotels_priced_for_dates']} priced for the dates, {ev['hotels_within_budget']} within budget; "
              f"{ev['precincts_with_no_hotel_within_budget']} of {ev['precincts']} precincts have no hotel within budget.",
              "", "## Scoring rules",
              "- Attraction score = 1/3 Wikipedia/Wikidata tag (1 or 0) + 1/3 hotels within 1 km "
              "(divided by the largest count) + 1/3 cheapest nearby nightly price (cheapest = 1, most "
              "expensive = 0, none within 1 km = 0). Ties: more hotels, wiki tag, name, OSM id.",
              "- Precinct score = 40% attractions (divided by the largest count) + 30% hotels within "
              "budget (divided by the largest count) + 30% fewer reported incidents (fewest = 1, most = 0). "
              "Median price is shown, not scored. Ties: fewer incidents, then precinct number.",
              "", "## Top 10 attractions",
              _md_table(top["top_attractions"],
                        ["rank", "name", "category", "area_id", "has_wiki", "hotels_within_1km",
                         "affordable_within_1km", "cheapest_hotel_name", "cheapest_hotel_nightly",
                         "area_avg_incidents", "score"],
                        ["Rank", "Attraction", "Type", "Precinct", "Wiki", "Hotels within 1 km",
                         "Within budget", "Cheapest nearby hotel", "Nightly USD",
                         "Avg reported incidents", "Score"]),
              "", "## Top 5 precincts",
              _md_table(top["top_neighbourhoods"],
                        ["rank", "neighbourhood", "n_attractions", "avg_incidents", "hotels_within_budget",
                         "median_nightly_within_budget", "score", "note"],
                        ["Rank", "Precinct", "Attractions", "Avg reported incidents",
                         "Hotels within budget", "Median nightly USD", "Score", "Note"]),
              "", "## Summary (LLM, number-checked)"]
    if top.get("summary"):
        lines += [top["summary"], "",
                  f"_Verified by the shared number checker after {llm.get('attempts')} attempt(s); "
                  f"model {llm.get('model')}, temperature 0._"]
    else:
        lines += ["The summary failed the number check (or no LLM was available), so only the "
                  "tables are shown.", f"Reason: {llm.get('reason')}"]
    if top.get("data_quality_warnings"):
        lines += ["", "## Data notes"] + [f"- {w}" for w in top["data_quality_warnings"]]
    lines += ["", "## Responsible use",
              "Rankings use reported incidents, which do not measure personal risk, and they can "
              "stigmatise the people who live in a precinct. Treat them as one input among many.",
              "", "Map and attraction data (c) OpenStreetMap contributors, ODbL.", ""]
    with open(paths[2], "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    with open(paths[3], "w", encoding="utf-8") as f:
        json.dump({"request": req, **llm}, f, indent=1, ensure_ascii=False)
    return paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, nargs="+", default=[3, 7, 12])
    ap.add_argument("--check-in", default="2027-03-15")
    ap.add_argument("--nights", type=int, default=3)
    ap.add_argument("--guests", type=int, default=2)
    ap.add_argument("--budget", type=float, default=250)
    a = ap.parse_args()
    for m in a.months:
        print(f"\n=== Month {m:02d} ===", flush=True)
        full = P.build_places(m, a.check_in, a.nights, a.guests, a.budget)
        top = P.get_places(m, a.check_in, a.nights, a.guests, a.budget, include_summary=True)
        for p in write_month(full, top):
            print("Saved", os.path.relpath(p, ROOT))
        print("Top 3 attractions:", ", ".join(r["name"] for r in top["top_attractions"][:3]))
        print("Top 5 precincts:", ", ".join(r["area_id"] for r in top["top_neighbourhoods"]))
        print("Summary:", top["summary_status"],
              f"after {top['llm_summary']['attempts']} attempt(s)",
              "" if top["summary"] else f"- {top['llm_summary']['reason']}")


if __name__ == "__main__":
    main()
