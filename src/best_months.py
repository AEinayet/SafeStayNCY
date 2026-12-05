"""Task 6: 2020-2024 daily temperatures plus 2022-2024 monthly incident totals."""
import calendar
import hashlib
import json
from pathlib import Path
import pandas as pd
from src.config import ROOT
from src.member1_data import load_monthly, source_metadata, data_fingerprint


def normalize(series):
    span = series.max() - series.min()
    return (series - series.min()) / span if span else pd.Series(0.0, index=series.index)


def calculate_best_months(incidents, temperatures, temperature_weight=0.5):
    if isinstance(temperature_weight, bool) or not 0 <= temperature_weight <= 1:
        raise ValueError("temperature_weight must be between 0 and 1")
    ny = temperatures[(temperatures.City == "New York") & temperatures.Year.between(2020, 2024)].copy()
    ny["date"] = pd.to_datetime(ny[["Year", "Month", "Day"]].rename(columns=str.lower), errors="coerce")
    ny["AvgTemperature"] = pd.to_numeric(ny.AvgTemperature, errors="coerce")
    valid = ny.date.notna() & ny.AvgTemperature.notna() & ny.AvgTemperature.ne(-99)
    removed = int((~valid).sum())
    ny = ny[valid]
    if ny.date.duplicated().any():
        raise ValueError("Duplicate NYC daily temperature dates; investigate before averaging")
    if set(ny.Month) != set(range(1, 13)):
        raise ValueError("Temperature data must cover every calendar month")
    if any(set(group.Year) != set(range(2020, 2025)) for _, group in ny.groupby("Month")):
        raise ValueError("Each temperature month must have observations in all five years, 2020-2024")
    monthly = ny.groupby("Month").agg(avg_temperature_f=("AvgTemperature", "mean"), temperature_days=("AvgTemperature", "size"))
    monthly.index.name = "month"
    city_by_year_month = incidents.groupby(["year", "month"]).total_incidents.sum()
    if len(city_by_year_month) != 36:
        raise ValueError("Incident data must contain all 36 city-month totals")
    monthly["avg_incidents"] = city_by_year_month.groupby("month").mean()
    monthly["distance_from_70_f"] = (monthly.avg_temperature_f - 70).abs()
    monthly["temperature_penalty"] = normalize(monthly.distance_from_70_f)
    monthly["incident_penalty"] = normalize(monthly.avg_incidents)
    monthly["combined_score"] = temperature_weight * monthly.temperature_penalty + (1-temperature_weight) * monthly.incident_penalty
    monthly = monthly.reset_index().sort_values(["combined_score", "month"])
    monthly["rank"] = range(1, 13)
    monthly["month_name"] = monthly.month.map(lambda m: calendar.month_name[m])
    monthly["recommended"] = monthly["rank"].le(3)
    audit = {"temperature_input_rows": len(temperatures), "nyc_rows_before_cleaning": int(sum((temperatures.City == 'New York') & temperatures.Year.between(2020, 2024))),
             "invalid_temperature_rows_removed": removed, "nyc_daily_rows": len(ny),
             "date_min": str(ny.date.min().date()), "date_max": str(ny.date.max().date()),
             "missing_calendar_days": len(pd.date_range("2020-01-01", "2024-12-31").difference(ny.date)),
             "rows_per_year": {str(int(y)): int(n) for y, n in ny.groupby("Year").size().items()},
             "temperature_weight": temperature_weight, "incident_weight": 1-temperature_weight}
    return monthly, audit


def get_best_months(*, temperature_weight=0.5, data_path=None, temperature_path=None):
    incidents = load_monthly(data_path)
    path = Path(temperature_path) if temperature_path else ROOT / "data/city_temperature.csv"
    table, audit = calculate_best_months(incidents, pd.read_csv(path), temperature_weight)
    rows = json.loads(table.to_json(orient="records", double_precision=12))
    return {"status": "ok", "city": "New York", "rows": rows, "top_three": rows[:3],
            "scoring_rule": "Lower is better: temperature_weight * minmax(abs(monthly_temperature_F - 70)) + (1-temperature_weight) * minmax(monthly_average_incidents). Constant components have penalty zero; ties use calendar month ascending.",
            "justification": "Equal default weights give weather comfort and reported-incident counts equal influence after scaling. This is a transparent preference rule, not a risk model or a learned optimum.",
            "sources": {**source_metadata(), "temperature_source": "Instructor-provided Group_Project_2_Dataset-1.zip / city_temperature.csv",
                        "temperature_period": "2020-2024", "temperature_units": "degrees F", "temperature_sha256": hashlib.sha256(path.read_bytes()).hexdigest()},
            "incident_data_sha256": data_fingerprint(incidents), "audit": audit}


def export_best_months(result, output_dir=None):
    folder = Path(output_dir) if output_dir else ROOT / "outputs"
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(result["rows"]).to_csv(folder / "t6_best_months.csv", index=False)
    (folder / "t6_result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
