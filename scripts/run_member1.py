"""Generate Tasks 2 and 6 from the existing Task 1 aggregate; no incident re-download."""
import argparse
from src.outlook import get_outlook, export_outlook
from src.best_months import get_best_months, export_best_months


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", nargs="+", type=int, default=[7, 12])
    parser.add_argument("--offline", action="store_true", help="Use cached LLM responses only; show tables if unavailable")
    parser.add_argument("--all-months", action="store_true", help="Precompute all month summaries for the live demo")
    args = parser.parse_args()
    result = export_best_months(get_best_months())
    print("Task 6 top months: " + ", ".join(r["month_name"] for r in result["top_three"]), flush=True)
    failed = []
    for month in (range(1, 13) if args.all_months else args.months):
        print(f"Task 2: computing month {month}...", flush=True)
        result = export_outlook(get_outlook(month, allow_api=not args.offline))
        print(f"Month {month}: {len(result['rows'])} precincts; summary {result['summary_status']}; {result['llm']['api_calls']} API calls", flush=True)
        if result["summary_status"] != "verified":
            failed.append(month)
            print(result.get("summary_error"), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
