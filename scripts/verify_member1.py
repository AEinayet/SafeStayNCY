"""Verify real outputs and exercise the exact functions teammates will import, offline."""
import json
from datetime import datetime, timezone
import pandas as pd
from src.config import ROOT
from src.outlook import get_outlook
from src.best_months import get_best_months
from src.member1_number_check import check_numbers

folder = ROOT / "outputs"
frame = pd.read_parquet(folder / "neighbourhood_month.parquet")
checks = []
for month in range(1, 13):
    result = get_outlook(month, allow_api=False)
    assert result["summary_status"] == "verified", (month, result.get("summary_error"))
    assert result["llm"]["api_calls"] == 0
    assert result["number_check"]["passed"]
    assert check_numbers(result["summary"], result["evidence"])["passed"]
    assert len(result["rows"]) == 78 and len(result["evidence"]) == 15
    table = pd.DataFrame(result["rows"]).set_index("area_id")
    independent = frame[frame.month == month].groupby("area_id").total_incidents.sum()/3
    for area, value in independent.items():
        assert abs(table.loc[area, "avg_incidents"] - value) < 1e-8
    assert abs(table.city_share_pct.sum()-100) < 1e-7
    assert ((table.avg_persons_incidents + table.avg_property_incidents + table.avg_other_incidents - table.avg_incidents).abs() < 1e-7).all()
    assert result["top_five_total_area_ids"] == [r["area_id"] for r in result["lists"]["most_incidents"]]
    csv = pd.read_csv(folder / f"t2_outlook_{month:02d}.csv", dtype={"area_id": str})
    pd.testing.assert_frame_equal(csv.set_index("area_id"), table, check_dtype=False)
    assert (folder / f"t2_summary_{month:02d}.md").exists()
    checks.append({"month": month, "precincts": len(table), "summary_check_passed": True, "offline_api_calls": 0})

best = get_best_months()
assert len(best["rows"]) == 12 and len(best["top_three"]) == 3
assert best["audit"]["nyc_daily_rows"] == 1827 and best["audit"]["missing_calendar_days"] == 0
for row in best["rows"]:
    raw_month_total = frame[frame.month == row["month"]].total_incidents.sum()/3
    assert abs(raw_month_total-row["avg_incidents"]) < 1e-7
    assert abs(row["combined_score"]-(row["temperature_penalty"]+row["incident_penalty"])/2) < 1e-9
assert [r["month_name"] for r in best["top_three"]] == ["September", "June", "February"]
status = {"passed": True, "verified_at": datetime.now(timezone.utc).isoformat(),
          "tasks": [1, 2, 6], "task2_months": checks, "task6_temperature_days": 1827,
          "task6_top_three": [r["month_name"] for r in best["top_three"]],
          "note": "These are Member 1 checks, not the required full-system Task 7 evaluation."}
(folder / "verification_status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
print("PASS: all 12 monthly outputs and summaries; zero API calls in offline teammate imports.")
print("PASS: Task 6 temperature coverage, score arithmetic, and ranking.")
