"""Task 2: monthly incident outlook, three rankings, and checked Groq summary."""
import calendar
import json
import re
from pathlib import Path
import pandas as pd
from src.config import ROOT, MAIN_MODEL
from src.member1_data import load_monthly, data_fingerprint, source_metadata
from src.member1_llm import chat_json
from src.member1_number_check import check_numbers, canonical

LIST_KEYS = ("most_incidents", "largest_seasonal_increase", "fewest_incidents")
SYSTEM_PROMPT = '''You write a brief traveler-friendly NYC reported-incident outlook using ONLY the supplied rows.
Return JSON with exactly these keys: observations (an array of 3 objects) and caution (a string).
Each observation must contain list_key, area_id (string), avg_incidents, city_share_pct, seasonal_ratio, and text.
For each of most_incidents, largest_seasonal_increase, fewest_incidents, use ONLY its rank-1 row.
Copy the 3 metric values exactly from that row. In its text, name the area as Precinct <area_id>,
state its average reported incidents and its share of the city, and describe its seasonal ratio
as a ratio to its own usual month. Use only that row's exact numbers, with no derived percentages.
Do not describe any other precinct in that observation. Use digits for all quantities; do not spell out numbers.
Use short sentences, avoid numbered lists, and do not invent hotel, population, safety, or crime-risk facts.
The caution must contain no numbers: explain that counts are reported incidents, not personal risk, and that
historical precinct changes or reporting coverage can affect low counts. Do not call any area safe or dangerous.
The text must be prose, not a copy of the JSON fields. No markdown fences. No claims outside the evidence.'''


def calculate_outlook(frame, month):
    if isinstance(month, bool) or not isinstance(month, int) or not 1 <= month <= 12:
        raise ValueError("month must be an integer from 1 to 12")
    chosen = frame[frame.month == month]
    totals = chosen.groupby(["area_id", "neighbourhood"])[
        ["total_incidents", "persons_incidents", "property_incidents", "other_incidents"]].sum().div(3)
    totals.columns = ["avg_incidents", "avg_persons_incidents", "avg_property_incidents", "avg_other_incidents"]
    result = totals.reset_index()
    baseline = frame.groupby("area_id").total_incidents.sum().div(36)
    result["baseline_avg_incidents"] = result.area_id.map(baseline)
    city_total = result.avg_incidents.sum()
    result["city_share_pct"] = result.avg_incidents / city_total * 100 if city_total else 0.0
    result["seasonal_ratio"] = result.avg_incidents.div(result.baseline_avg_incidents.where(result.baseline_avg_incidents.ne(0)))
    result["month"] = month
    result["higher_than_usual"] = result.seasonal_ratio.gt(1)
    result["years_with_incidents"] = result.area_id.map(chosen.assign(has_incidents=chosen.total_incidents.gt(0)).groupby("area_id").has_incidents.sum())
    result["months_with_incidents"] = result.area_id.map(frame.assign(has_incidents=frame.total_incidents.gt(0)).groupby("area_id").has_incidents.sum())
    result["known_precinct_change"] = result.area_id.isin(["105", "113", "116"])
    result["_numeric_id"] = result.area_id.astype(int)
    orders = {
        "most_incidents": result.sort_values(["avg_incidents", "_numeric_id"], ascending=[False, True]),
        "largest_seasonal_increase": result.sort_values(["seasonal_ratio", "_numeric_id"], ascending=[False, True], na_position="last"),
        "fewest_incidents": result.sort_values(["avg_incidents", "_numeric_id"], ascending=[True, True]),
    }
    lists = {}
    for key, ordered in orders.items():
        top = ordered.head(5).drop(columns="_numeric_id").copy()
        top["list_key"] = key
        top["rank"] = range(1, len(top) + 1)
        lists[key] = json.loads(top.to_json(orient="records", double_precision=12))
        result[f"in_{key}"] = result.area_id.isin(top.area_id)
    result = result.sort_values("_numeric_id").drop(columns="_numeric_id")
    return result, lists


def display_evidence(lists):
    rows = []
    for key in LIST_KEYS:
        for item in lists[key]:
            row = dict(item)
            for field in ("avg_incidents", "avg_persons_incidents", "avg_property_incidents", "avg_other_incidents", "baseline_avg_incidents"):
                row[field] = round(row[field], 1)
            row["city_share_pct"] = round(row["city_share_pct"], 2)
            if row["seasonal_ratio"] is not None:
                row["seasonal_ratio"] = round(row["seasonal_ratio"], 3)
            rows.append(row)
    return rows


def validate_summary(payload, evidence):
    if not isinstance(payload, dict) or not isinstance(payload.get("observations"), list) or len(payload["observations"]) != 3:
        return {"passed": False, "reason": "Expected exactly three observations"}
    texts, checked, seen = {}, [], set()
    for observation in payload["observations"]:
        if not isinstance(observation, dict):
            return {"passed": False, "reason": "Observation must be an object"}
        key = observation.get("list_key")
        if key not in LIST_KEYS or key in seen:
            return {"passed": False, "reason": "Missing or duplicate ranking list"}
        seen.add(key)
        row = next(r for r in evidence if r["list_key"] == key and r["rank"] == 1)
        if str(observation.get("area_id")) != row["area_id"]:
            return {"passed": False, "reason": "Wrong precinct for ranking"}
        for field in ("avg_incidents", "city_share_pct", "seasonal_ratio"):
            if observation.get(field) != row[field]:
                return {"passed": False, "reason": f"Wrong {field} for precinct"}
        text = observation.get("text", "")
        if not isinstance(text, str) or not text.strip():
            return {"passed": False, "reason": "Missing prose"}
        areas = re.findall(r"\bprecinct\s+(\d+)\b", text, re.I)
        if not areas or any(a != row["area_id"] for a in areas):
            return {"passed": False, "reason": "Text refers to wrong precinct"}
        check = check_numbers(text, [row])
        if not check["passed"]:
            return {"passed": False, "reason": "Unsupported row-specific number", **check}
        for field in ("avg_incidents", "city_share_pct", "seasonal_ratio"):
            if row[field] is not None and canonical(row[field]) not in [canonical(x) for x in check["checked_numbers"]]:
                return {"passed": False, "reason": f"Text omits required {field}"}
        texts[key] = text.strip()
        checked.append(check)
    caution = payload.get("caution", "")
    if not isinstance(caution, str) or not caution.strip() or not check_numbers(caution, [])["passed"]:
        return {"passed": False, "reason": "Caution missing or includes unsupported numbers"}
    labels = {"most_incidents": "Most reported incidents: ", "largest_seasonal_increase": "Largest seasonal ratio: ", "fewest_incidents": "Fewest reported incidents: "}
    summary = "\n\n".join([labels[key] + texts[key] for key in LIST_KEYS] + [caution.strip()])
    check = check_numbers(summary, evidence)
    return {**check, "summary": summary, "row_checks": checked}


def get_outlook(month, *, include_summary=True, allow_api=True, data_path=None):
    frame = load_monthly(data_path)
    table, lists = calculate_outlook(frame, month)
    evidence = display_evidence(lists)
    result = {"status": "ok", "city": "New York", "month": month, "month_name": calendar.month_name[month],
              "rows": json.loads(table.to_json(orient="records", double_precision=12)), "lists": lists,
              "top_five_total_area_ids": [r["area_id"] for r in lists["most_incidents"]],
              "summary": None, "summary_status": "not_requested", "number_check": None,
              "evidence": evidence, "sources": source_metadata(), "data_sha256": data_fingerprint(frame),
              "data_quality_warnings": ["Precinct 116 opened on 2024-12-18. Its low historical counts and large seasonal ratio are not evidence of safety or a recurring seasonal pattern. Boundary changes also affect precincts 105 and 113. Display this warning with the rankings."],
              "llm": {"model": MAIN_MODEL, "api_calls": 0, "attempts": []}}
    if not include_summary:
        return result
    for attempt in range(3):
        user = json.dumps({"month_name": result["month_name"], "evidence_rows": evidence,
                           "instruction": "Summarize the rank-1 row from each list."}, ensure_ascii=False)
        if attempt:
            user += "\nYour previous attempt failed validation: " + str(result.get("summary_error")) + ". Copy exact row values and obey the JSON schema."
        try:
            raw, metadata = chat_json(SYSTEM_PROMPT, user, allow_api=allow_api)
            result["llm"]["api_calls"] += metadata["api_calls"]
            content = raw["choices"][0]["message"]["content"]
            payload = json.loads(content)
            validation = validate_summary(payload, evidence)
            result["llm"]["attempts"].append({**metadata, "passed": validation["passed"]})
            if validation["passed"]:
                result.update(summary=validation.pop("summary"), summary_status="verified", number_check=validation)
                result.pop("summary_error", None)
                return result
            result["summary_error"] = validation.get("reason", "Number check failed")
        except (RuntimeError, KeyError, IndexError, TypeError, ValueError) as exc:
            result["summary_error"] = str(exc)
            break
    result["summary_status"] = "table_only"
    result["number_check"] = {"passed": False, "reason": result.get("summary_error")}
    return result


def export_outlook(result, output_dir=None):
    folder = Path(output_dir) if output_dir else ROOT / "outputs"
    folder.mkdir(parents=True, exist_ok=True)
    month = result["month"]
    pd.DataFrame(result["rows"]).to_csv(folder / f"t2_outlook_{month:02d}.csv", index=False)
    (folder / f"t2_evidence_{month:02d}.json").write_text(json.dumps(result["evidence"], indent=2), encoding="utf-8")
    (folder / f"t2_result_{month:02d}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    if result["summary_status"] != "not_requested":
        prose = result["summary"] or "No LLM summary passed validation. Show the computed tables instead."
        text = (f"# New York reported incidents: {result['month_name']}\n\n{prose}\n\n"
                f"Source: NYPD Complaint Data Historic (qgea-i56i), 2022–2024.\n"
                f"Data downloaded: {result['sources']['download_completed_at']}.\n"
                f"Main model: {MAIN_MODEL}. Summary status: {result['summary_status']}.\n"
                "Evidence averages are rounded to one decimal, city shares to two, and ratios to three.\n")
        text += "\nData comparability: " + result["data_quality_warnings"][0] + "\nSource: " + result["sources"]["precinct_116_history_source"] + "\n"
        (folder / f"t2_summary_{month:02d}.md").write_text(text, encoding="utf-8")
    return result
