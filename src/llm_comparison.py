"""Task 3: how far can an LLM's idea of NYC incidents be trusted? (Member 3)

Target (identical for both models and both prompt conditions):
  the average MONTHLY number of reported incidents per police precinct over
  2022-2024 (36 months), computed from Member 1's Task 1 table
  outputs/neighbourhood_month.parquet as sum(total_incidents) / 36.

Conditions:
  no_data    the model gets only the list of precinct ids and must rate every
             precinct 1-5 (5 = most reported incidents) and estimate its
             average monthly incidents from its own knowledge.
  with_data  the same request, plus the true averages as CSV.

Models: openai/gpt-oss-120b on Groq and the second model from config
(Gemini Flash by default; Ollama possible). Temperature 0, system + user
messages, JSON output, all prompts and raw replies saved.

Validation per reply: valid JSON, every listed precinct present once,
no invented precincts, integer rating 1-5, non-negative numeric estimate.
A reply that fails is retried up to MAX_RETRIES times with the problems named;
failures and retries are recorded. The last reply is scored even if partial
(missing precincts are counted as skipped, not filled in).

Metrics:
  spearman      Spearman rank correlation between the 1-5 rating and the true
                average. Ties get average ranks (deterministic); computed over
                precincts the model rated.
  top5_overlap  |model top 5 ∩ true top 5|. Model top 5 = highest rating, ties
                broken by higher estimate, then lower precinct number. True top
                5 = highest average, ties by lower precinct number.
  median_pct_error  median of |estimate - true| / true * 100 over precincts
                with a true average > 0 (true zeros are excluded and counted).
  skipped / invented / duplicates  coverage failures.

Run:  python src/llm_comparison.py                 (all that is possible)
      python src/llm_comparison.py --only no_data  (before Task 1 exists)
"""

import argparse
import csv
import json
import os
import statistics
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import geo  # noqa: E402
import llm_client  # noqa: E402

PRECINCTS_PATH = os.path.join(config.DATA, "processed", "precincts.geojson")
TASK1_TABLE = os.path.join(config.OUTPUTS, "neighbourhood_month.parquet")
OUT_ANSWERS = os.path.join(config.OUTPUTS, "t3_llm_answers.json")
OUT_COMPARISON = os.path.join(config.OUTPUTS, "t3_comparison.csv")
OUT_METRICS = os.path.join(config.OUTPUTS, "t3_metrics.txt")
MONTHS_IN_PERIOD = 36
MAX_RETRIES = 2
BIG_MAX_TOKENS = 16384   # used after an empty reply (gpt-oss reasoning used up the default)
CONDITIONS = ("no_data", "with_data")

SYSTEM = """You are helping evaluate knowledge of New York City police data.
Reply with ONLY one JSON object of this form:
{"ratings": [{"area_id": "<precinct number as given>", "rating": <integer 1-5>, "estimated_monthly_incidents": <number>}, ...]}
Include every precinct in the list exactly once and no others."""

TASK_TEXT = """For each New York City police precinct below, give:
- rating: 1 to 5, where 5 means among the MOST reported crime incidents (NYPD complaints) and 1 among the fewest, relative to the other precincts listed;
- estimated_monthly_incidents: your estimate of the AVERAGE NUMBER OF REPORTED INCIDENTS PER MONTH in that precinct over 2022-2024.
Precincts ({n}): {ids}"""

DATA_TEXT = """
Here are the actual averages from NYPD complaint data (average reported incidents per month, 2022-2024), as CSV:
{csv}
Use these numbers."""


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------
def area_list():
    ids = [a for a, _ in geo.load_precincts(PRECINCTS_PATH) if a is not None]
    return sorted(set(ids), key=int)


def load_truth(path=TASK1_TABLE):
    """{area_id: average monthly incidents 2022-2024} from Member 1's table, or None."""
    if not os.path.exists(path):
        return None
    import pandas as pd
    df = pd.read_parquet(path)
    df["area_id"] = df["area_id"].map(geo.normalize_area_id)
    df = df[(df["year"] >= 2022) & (df["year"] <= 2024)]
    sums = df.groupby("area_id")["total_incidents"].sum()
    return {a: round(float(v) / MONTHS_IN_PERIOD, 2) for a, v in sums.items()}


def build_prompt(ids, truth=None):
    text = TASK_TEXT.format(n=len(ids), ids=", ".join(ids))
    if truth is not None:
        rows = "\n".join(f"{a},{truth.get(a, 0)}" for a in ids)
        text += DATA_TEXT.format(csv="area_id,avg_monthly_incidents\n" + rows)
    return text


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def validate(text, ids):
    """Parse and check one reply. Returns (parsed {area_id: (rating, est)}, report)."""
    report = {"valid_json": False, "missing": [], "invented": [], "duplicates": [],
              "bad_rating": [], "bad_estimate": []}
    try:
        obj = llm_client.parse_json(text)
    except ValueError:
        return {}, report
    items = obj.get("ratings") if isinstance(obj, dict) else obj
    if not isinstance(items, list):
        return {}, report
    report["valid_json"] = True
    wanted, seen, parsed = set(ids), set(), {}
    for it in items:
        if not isinstance(it, dict):
            continue
        a = geo.normalize_area_id(it.get("area_id"))
        if a is None or a not in wanted:
            report["invented"].append(str(it.get("area_id")))
            continue
        if a in seen:
            report["duplicates"].append(a)
            continue
        seen.add(a)
        r, e = it.get("rating"), it.get("estimated_monthly_incidents")
        try:
            r_ok = float(r) == int(float(r)) and 1 <= int(float(r)) <= 5
        except (TypeError, ValueError):
            r_ok = False
        try:
            e_val = float(e)
            e_ok = e_val >= 0 and e_val == e_val
        except (TypeError, ValueError):
            e_ok = False
        if not r_ok:
            report["bad_rating"].append(a)
        if not e_ok:
            report["bad_estimate"].append(a)
        if r_ok and e_ok:
            parsed[a] = (int(float(r)), e_val)
    report["missing"] = [a for a in ids if a not in seen]
    return parsed, report


def report_ok(rep):
    return rep["valid_json"] and not any(rep[k] for k in
                                         ("missing", "invented", "duplicates", "bad_rating", "bad_estimate"))


def describe(rep):
    if not rep["valid_json"]:
        return "the reply was not valid JSON in the required form"
    parts = []
    for k, label in (("missing", "missing precincts"), ("invented", "precincts not in the list"),
                     ("duplicates", "duplicated precincts"), ("bad_rating", "ratings not 1-5"),
                     ("bad_estimate", "estimates not a non-negative number")):
        if rep[k]:
            parts.append(f"{label}: {', '.join(rep[k][:20])}")
    return "; ".join(parts)


# ---------------------------------------------------------------------------
# Model calls
# ---------------------------------------------------------------------------
def ask(provider, ids, truth=None):
    """Run one model under one condition with bounded retries; return a record.

    Attempt 1 asks for every precinct. A retry asks again only for precincts
    still missing or invalid (same wording, same data rows for them) and merges
    the valid answers. If the provider's strict JSON mode rejects a reply, the
    retry runs without JSON mode (the reply is still parsed and validated).
    Every attempt, its raw reply and its validation report are recorded, so
    first-attempt coverage stays visible in the report.
    """
    user = build_prompt(ids, truth)
    attempts, merged = [], {}
    first_report = None
    json_mode = True
    max_tokens = None             # provider default first; raised if reasoning eats it
    todo = list(ids)
    for attempt in range(1 + MAX_RETRIES):
        asked = len(todo)
        if attempt == 0:
            prompt = user
        else:
            prompt = (build_prompt(todo, truth) +
                      f"\n\n(Your previous reply had problems: {last_problem}. "
                      "Answer for exactly these precincts.)")
        try:
            r = llm_client.chat(SYSTEM, prompt, provider=provider, json_mode=json_mode,
                                max_tokens=max_tokens, fallback=False, timeout=180)
        except llm_client.LLMError as e:
            attempts.append({"attempt": attempt + 1, "asked_for": asked, "json_mode": json_mode,
                             "max_tokens": max_tokens,
                             "error": str(e)})
            last_problem = "the reply could not be produced as valid JSON"
            if "json_validate_failed" in str(e):
                json_mode = False
            if "empty answer" in str(e):
                # gpt-oss spends its default output budget on reasoning tokens
                # (finish_reason "length", no answer text); give the retry room.
                max_tokens = BIG_MAX_TOKENS
            continue
        parsed, rep = validate(r["text"], todo)
        if attempt == 0:
            first_report = rep
        merged.update(parsed)
        todo = [a for a in ids if a not in merged]
        attempts.append({"attempt": attempt + 1, "asked_for": asked,
                         "json_mode": json_mode, "max_tokens": max_tokens,
                         "model": r["model"], "source": r["source"],
                         "retrieved_utc": r["retrieved_utc"], "prompt": prompt,
                         "raw_response": r["text"], "validation": rep,
                         "valid_answers": len(parsed), "ok": report_ok(rep)})
        if not todo:
            break
        last_problem = describe(rep)
    model = next((a["model"] for a in attempts if "model" in a),
                 llm_client.PROVIDERS[provider]["model"])
    return {"provider": provider, "model": model, "temperature": config.TEMPERATURE,
            "system_prompt": SYSTEM, "user_prompt": user,
            "attempts": attempts, "retries": len(attempts) - 1,
            "first_attempt_answers": attempts[0].get("valid_answers", 0),
            "first_attempt_error": attempts[0].get("error"),
            "first_attempt_report": first_report,
            "final_ok": not todo, "still_missing": todo,
            "answers": {a: {"rating": v[0], "estimated_monthly_incidents": v[1]}
                        for a, v in sorted(merged.items(), key=lambda kv: int(kv[0]))}}


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
def ranks(values):
    """Average ranks (1 = smallest); ties share the mean rank."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return out


def spearman(x, y):
    if len(x) < 3:
        return None
    rx, ry = ranks(x), ranks(y)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    return None if vx == 0 or vy == 0 else cov / (vx * vy) ** 0.5


def true_top5(truth):
    return sorted(truth, key=lambda a: (-truth[a], int(a)))[:5]


def model_top5(answers):
    return sorted(answers, key=lambda a: (-answers[a]["rating"],
                                          -answers[a]["estimated_monthly_incidents"], int(a)))[:5]


def metrics(rec, truth, ids):
    ans = {a: v for a, v in rec["answers"].items() if a in truth}
    common = sorted(ans, key=int)
    rho = spearman([ans[a]["rating"] for a in common], [truth[a] for a in common])
    errs, zeros = [], 0
    for a in common:
        t = truth[a]
        if t == 0:
            zeros += 1
            continue
        errs.append(abs(ans[a]["estimated_monthly_incidents"] - t) / t * 100)
    reps = [a["validation"] for a in rec["attempts"] if "validation" in a]
    last = {"invented": sorted({x for r in reps for x in r.get("invented", [])}),
            "duplicates": sorted({x for r in reps for x in r.get("duplicates", [])})}
    t5, m5 = true_top5(truth), model_top5(ans)
    return {"spearman_rating_vs_true": None if rho is None else round(rho, 3),
            "top5_overlap": len(set(t5) & set(m5)), "model_top5": m5, "true_top5": t5,
            "median_pct_error": round(statistics.median(errs), 1) if errs else None,
            "precincts_scored": len(common), "true_zero_excluded": zeros,
            "skipped": len([a for a in ids if a not in rec["answers"]]),
            "invented": len(last.get("invented", [])),
            "duplicates": len(last.get("duplicates", [])),
            "first_attempt_answers": rec.get("first_attempt_answers"),
            "retries": rec["retries"], "final_reply_valid": rec["final_ok"]}


# ---------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------
def write_outputs(runs, truth, ids):
    with open(OUT_ANSWERS, "w", encoding="utf-8") as fh:
        json.dump({"created_utc": datetime.now(timezone.utc).isoformat(),
                   "target": "average monthly reported incidents per precinct, 2022-2024 "
                             "(sum of Task 1 total_incidents / 36)",
                   "areas": ids, "runs": runs}, fh, indent=1, ensure_ascii=False)
    keys = sorted(runs)
    with open(OUT_COMPARISON, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        head = ["area_id", "neighbourhood", "true_avg_monthly_incidents"]
        for k in keys:
            head += [f"{k}_rating", f"{k}_estimate"]
        w.writerow(head)
        for a in ids:
            row = [a, f"Precinct {a}", truth.get(a) if truth else ""]
            for k in keys:
                v = runs[k]["answers"].get(a)
                row += [v["rating"] if v else "", v["estimated_monthly_incidents"] if v else ""]
            w.writerow(row)
    lines = ["Task 3: LLM ratings vs reported incident data (Member 3)",
             f"Created {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
             "Target: average monthly reported incidents per precinct, 2022-2024 "
             "(Task 1 total_incidents summed over 36 months / 36).",
             f"Precincts asked: {len(ids)} (NYC Police Precincts y76i-bdw7).", ""]
    for k in keys:
        r = runs[k]
        miss = r.get("still_missing") or []
        lines.append(f"[{k}] {r['provider']} {r['model']} temperature={r['temperature']}: "
                     f"first attempt {r.get('first_attempt_answers')}/{len(ids)} valid, "
                     f"after {r['retries']} retries {len(r['answers'])}/{len(ids)}"
                     + (f"; never answered: {', '.join(miss)}" if miss else ""))
        if r.get("first_attempt_error"):
            lines.append("    first attempt failed: " + r["first_attempt_error"].split(":")[0]
                         + (" (json_validate_failed)" if "json_validate_failed" in r["first_attempt_error"] else ""))
        for a in r.get("attempts", [])[1:]:
            if a.get("error"):
                lines.append(f"    attempt {a['attempt']} failed: {a['error'].strip()[:60]}")
        fr = r.get("first_attempt_report") or {}
        if fr.get("missing"):
            lines.append(f"    first attempt skipped: {', '.join(fr['missing'])}")
    lines.append("")
    if truth is None:
        lines.append("METRICS PENDING: outputs/neighbourhood_month.parquet (Task 1) is not "
                     "available yet, so the with_data condition and all metrics have not run.")
    else:
        hdr = f"{'run':32} {'spearman':>9} {'top5':>5} {'median%err':>11} {'skipped':>8} {'invented':>9} {'retries':>8}"
        lines += [hdr, "-" * len(hdr)]
        for k in keys:
            m = runs[k]["metrics"]
            lines.append(f"{k:32} {str(m['spearman_rating_vs_true']):>9} {m['top5_overlap']:>5} "
                         f"{str(m['median_pct_error']):>11} {m['skipped']:>8} {m['invented']:>9} "
                         f"{m['retries']:>8}")
        lines += ["", "True top 5: " + ", ".join(true_top5(truth))]
        for k in keys:
            lines.append(f"{k} top 5: " + ", ".join(runs[k]["metrics"]["model_top5"]))
        lines += ["", "Tie rules: Spearman uses average ranks; model top 5 = rating desc, "
                  "estimate desc, precinct number asc; true top 5 = average desc, precinct "
                  "number asc. Precincts with a true average of 0 are excluded from median "
                  "percentage error."]
    with open(OUT_METRICS, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=CONDITIONS)
    args = ap.parse_args()
    ids = area_list()
    truth = load_truth()
    providers = [config.MAIN_PROVIDER, config.SECOND_PROVIDER]
    runs = {}
    if os.path.exists(OUT_ANSWERS):                 # keep earlier runs
        with open(OUT_ANSWERS, encoding="utf-8") as fh:
            runs = json.load(fh).get("runs", {})
    for cond in CONDITIONS:
        if args.only and cond != args.only:
            continue
        if cond == "with_data" and truth is None:
            print("skip with_data: Task 1 table not found at", TASK1_TABLE)
            continue
        for p in providers:
            key = f"{p}_{cond}"
            print("running", key, "...", flush=True)
            runs[key] = ask(p, ids, truth if cond == "with_data" else None)
            runs[key]["condition"] = cond
            print(f"  {len(runs[key]['answers'])}/{len(ids)} precincts, retries={runs[key]['retries']}")
    if truth is not None:
        for k in runs:
            runs[k]["metrics"] = metrics(runs[k], truth, ids)
    write_outputs(runs, truth, ids)
    print("wrote", OUT_ANSWERS, OUT_COMPARISON, OUT_METRICS)


if __name__ == "__main__":
    main()
