"""Task 7: evaluate the integrated assistant (Member 3).

    python tests/run_evaluation.py           # saved API responses only (reproducible)
    python tests/run_evaluation.py --live    # first run: fetch hotel prices not yet saved
    python tests/run_evaluation.py --ids B01 O18

Every request in tests/evaluation_requests.json runs through the real
assistant (src/assistant.py, the code the Streamlit app uses), turn by turn,
from a fresh conversation, with the documented reference date.

Per turn we record expected vs actual action, route and seven fields, the
number check, an independently derived key number, elapsed time, and LLM vs
other API calls (live and cached). Results: outputs/t7_evaluation.csv and
outputs/t7_summary.txt.

Scoring rules (also in the report):
  * Fields: city case-insensitive; dates, integers and budgets exact;
    preferences match when both are empty, or when at least half of the
    expected keywords appear in the extracted preferences (wording varies).
  * Action must equal the label (answer / ask / decline). An "error" reply
    (service or teammate function unavailable) never counts as correct.
  * Route: the set of task functions that ran must equal the label.
  * Key number: for hotel answers, the cheapest in-budget nightly price is
    computed directly from Task 4's search on the same frozen data (no LLM)
    and must appear in the reply text or its tables.
"""

import argparse
import csv
import json
import os
import re
import statistics
import sys
import time
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import assistant as A  # noqa: E402
import config  # noqa: E402

REQUESTS = os.path.join(ROOT, "tests", "evaluation_requests.json")
OUT_CSV = os.path.join(config.OUTPUTS, "t7_evaluation.csv")
OUT_SUMMARY = os.path.join(config.OUTPUTS, "t7_summary.txt")
STOP = {"the", "a", "an", "of", "to", "in", "for", "and", "near", "most", "best"}


def _words(items):
    return {w for p in items for w in re.findall(r"[a-z0-9.]+", str(p).lower()) if w not in STOP}


def field_ok(name, exp, act):
    if name == "preferences":
        exp, act = exp or [], act or []
        if not exp:
            return not act
        ew = _words(exp)
        return bool(ew) and len(ew & _words(act)) >= max(1, len(ew) / 2)
    if exp is None or act is None:
        return exp is None and act is None
    if name == "city":
        return str(exp).strip().lower() == str(act).strip().lower()
    if name in ("nights", "guests", "month", "max_price_per_night"):
        try:
            return float(exp) == float(act)
        except (TypeError, ValueError):
            return False
    return str(exp) == str(act)


def expected_key_number(fields, route, allow_live):
    """Cheapest in-budget nightly price straight from Task 4 (no LLM), or None."""
    if "hotels" not in route:
        return None
    import hotels
    res = hotels.search_hotels(fields["check_in"], fields["nights"], fields["guests"],
                               fields["max_price_per_night"], fields["month"],
                               allow_live=allow_live)
    a = res.get("answer_a")
    return a["nightly_price"] if a else "none"


def number_shown(value, result):
    if value is None:
        return None
    blob = result["text"] + json.dumps(result.get("tables"), default=str)
    if value == "none":
        return not any(result.get("tables", {}).get(k) for k in result.get("tables", {})
                       if "within budget" in k.lower())
    v = float(value)
    pats = {f"{v:.0f}", f"{v:.1f}", f"{v:.2f}", f"{v:,.0f}"}
    return any(re.search(r"(?<![\d.])" + re.escape(p) + r"(?![\d])", blob) for p in pats)


def cause(exp_action, r, wrong):
    if r["action"] == "error":
        return "teammate function not delivered yet" if "isn't available" in r["text"] \
            else "service error: " + r["text"][:80]
    if r["action"] != exp_action:
        return f"expected {exp_action}, got {r['action']}"
    if wrong:
        return "field mismatch: " + ", ".join(wrong)
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="allow live hotel API calls")
    ap.add_argument("--ids", nargs="*")
    args = ap.parse_args()
    spec = json.load(open(REQUESTS, encoding="utf-8"))
    ref = date.fromisoformat(spec["reference_date"])
    reqs = [r for r in spec["requests"] if not args.ids or r["id"] in args.ids]

    rows = []
    for req in reqs:
        bot = A.Assistant(today=ref, allow_live=args.live)
        for ti, turn in enumerate(req["turns"], 1):
            exp = turn["expected"]
            r = bot.handle(turn["user"])
            act = r["fields"] or {}
            oks = {k: field_ok(k, exp["fields"].get(k), act.get(k)) for k in A.FIELDS}
            wrong = [k for k, ok in oks.items() if not ok]
            exp_route = sorted(exp.get("route", [])) if exp["action"] == "answer" else []
            act_route = sorted(r["route"]) if r["action"] == "answer" else []
            key = None
            if r["action"] == "answer" and exp["action"] == "answer":
                key = expected_key_number(act, act_route, args.live)
            shown = number_shown(key, r) if key is not None else None
            if exp.get("expect_no_results"):
                shown = number_shown("none", r) if r["action"] == "answer" else False
            api = r.get("api_calls") or {}
            row = {"id": req["id"], "turn": ti, "source": req["source"], "category": req["category"],
                   "user": turn["user"],
                   "expected_action": exp["action"], "actual_action": r["action"],
                   "action_ok": r["action"] == exp["action"],
                   "expected_route": "+".join(exp_route), "actual_route": "+".join(act_route),
                   "route_ok": exp_route == act_route,
                   "fields_correct": sum(oks.values()), "fields_total": len(A.FIELDS),
                   "fields_wrong": ";".join(wrong),
                   "number_check": ("passed" if r.get("summary_verified") else "failed")
                   if r.get("summary_verified") is not None else "n/a",
                   "number_check_attempts": r.get("check_attempts", ""),
                   "key_number_expected": "" if key is None else key,
                   "key_number_in_reply": "" if shown is None else shown,
                   "elapsed_s": r["elapsed_s"], "llm_calls": r["llm_calls"],
                   "api_calls_live": api.get("api_live", 0), "api_calls_cached": api.get("api_cache", 0),
                   "llm_cached_replies": api.get("llm_cache", 0),
                   "fallback_used": r.get("fallback_used", False),
                   "fallback_reason": " | ".join(r.get("fallback_reasons") or []),
                   "failure_cause": cause(exp["action"], r, wrong),
                   "expected_fields": json.dumps(exp["fields"]), "actual_fields": json.dumps(act),
                   "reply": r["text"]}
            rows.append(row)
            flag = "ok " if row["action_ok"] and not wrong and row["route_ok"] else "BAD"
            print(f"{flag} {req['id']}.{ti} {r['action']:8} fields {row['fields_correct']}/7 "
                  f"route={row['actual_route'] or '-'} {row['failure_cause']}", flush=True)
            time.sleep(0.2)

    with open(OUT_CSV, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    write_summary(rows, spec, args.live)
    print(open(OUT_SUMMARY, encoding="utf-8").read())


def pct(n, d):
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "n/a"


def write_summary(rows, spec, live):
    n = len(rows)
    fc = sum(r["fields_correct"] for r in rows)
    per_field = {k: sum(field_ok(k, json.loads(r["expected_fields"]).get(k),
                                 json.loads(r["actual_fields"]).get(k)) for r in rows)
                 for k in A.FIELDS}
    asks = [r for r in rows if r["expected_action"] == "ask"]
    decl = [r for r in rows if r["expected_action"] == "decline"]
    ans = [r for r in rows if r["expected_action"] == "answer"]
    nc = [r for r in rows if r["number_check"] != "n/a"]
    keyed = [r for r in rows if r["key_number_in_reply"] != ""]
    full = [r for r in rows if r["action_ok"] and r["route_ok"] and not r["fields_wrong"]]
    lines = [
        "Task 7: integrated assistant evaluation (Member 3)",
        f"Requests: {len({r['id'] for r in rows})} ({sum(1 for x in spec['requests'] if x['source'] == 'appendix_b')} "
        f"Appendix B + own), turns scored: {n}. Reference date {spec['reference_date']}.",
        f"Model: {config.GROQ_MODEL} on Groq, temperature {config.TEMPERATURE}. Hotel prices: "
        + ("live calls allowed for prices not yet saved." if live else
           "saved (frozen) Xotelo responses only, for reproducible scoring."),
        "",
        f"Turns fully correct (action, route, all 7 fields): {pct(len(full), n)}",
        f"Field accuracy: {pct(fc, n * len(A.FIELDS))}",
        "  per field: " + ", ".join(f"{k} {pct(v, n)}" for k, v in per_field.items()),
        f"Action accuracy: {pct(sum(r['action_ok'] for r in rows), n)}",
        f"  correct asks: {pct(sum(r['action_ok'] for r in asks), len(asks))}",
        f"  correct declines: {pct(sum(r['action_ok'] for r in decl), len(decl))}",
        f"  correct answers: {pct(sum(r['action_ok'] for r in ans), len(ans))}",
        f"Route accuracy (answer turns): {pct(sum(r['route_ok'] for r in ans if r['action_ok']), sum(r['action_ok'] for r in ans))}",
        f"Number checks passed: {pct(sum(r['number_check'] == 'passed' for r in nc), len(nc))}",
        f"Key number shown correctly (hotel answers vs direct Task 4 result): "
        f"{pct(sum(r['key_number_in_reply'] is True for r in keyed), len(keyed))}",
        f"Elapsed per turn: mean {statistics.fmean(r['elapsed_s'] for r in rows):.1f} s, "
        f"max {max(r['elapsed_s'] for r in rows):.1f} s",
        f"LLM calls: {sum(r['llm_calls'] for r in rows)} total "
        f"({sum(r['llm_cached_replies'] for r in rows)} answered from the LLM cache); "
        f"other API calls: {sum(r['api_calls_live'] for r in rows)} live, "
        f"{sum(r['api_calls_cached'] for r in rows)} from cache",
        f"Backup model used: {sum(1 for r in rows if r['fallback_used'])} turn(s)",
        "", "Failures:"]
    for r in rows:
        if r["failure_cause"] or not r["route_ok"]:
            lines.append(f"  {r['id']}.{r['turn']} {r['category']}: "
                         f"{r['failure_cause'] or 'route ' + r['actual_route'] + ' vs ' + r['expected_route']}")
    with open(OUT_SUMMARY, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
