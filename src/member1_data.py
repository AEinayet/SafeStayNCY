"""Read the small, validated Task 1 aggregate without starting Spark in the web app."""
import hashlib
import json
from pathlib import Path
import pandas as pd
from src.config import ROOT


def load_monthly(path=None):
    path = Path(path) if path else ROOT / "outputs/neighbourhood_month.parquet"
    frame = pd.read_parquet(path)
    frame["area_id"] = frame.area_id.astype(str)
    if frame.duplicated(["area_id", "year", "month"]).any():
        raise ValueError("Duplicate area/year/month rows in Task 1 input")
    expected = {(year, month) for year in (2022, 2023, 2024) for month in range(1, 13)}
    for area, group in frame.groupby("area_id"):
        if set(zip(group.year, group.month)) != expected:
            raise ValueError(f"Incomplete 36-month calendar for precinct {area}")
    counts = ["persons_incidents", "property_incidents", "other_incidents"]
    if not frame[counts].sum(axis=1).eq(frame.total_incidents).all():
        raise ValueError("Task 1 category counts do not reconcile")
    return frame


def data_fingerprint(frame):
    stable = frame.sort_values(["area_id", "year", "month"]).to_csv(index=False)
    return hashlib.sha256(stable.encode()).hexdigest()


def source_metadata():
    audit = ROOT / "outputs/t1_audit.json"
    data = json.loads(audit.read_text(encoding="utf-8")) if audit.exists() else {}
    return {"city": "New York", "incident_source": "https://data.cityofnewyork.us/resource/qgea-i56i.json",
            "incident_period": "2022-2024", "area_definition": "NYPD police precinct",
            "download_completed_at": data.get("download", {}).get("finished_at"),
            "boundary_source": "https://data.cityofnewyork.us/resource/y76i-bdw7.geojson",
            "precinct_116_history_source": "https://www.nyc.gov/mayors-office/news/2024/12/mayor-adams-nypd-commissioner-tisch-ddc-commissioner-foley-open-new-116th-precinct-station-house",
            "precinct_116_opened": "2024-12-18",
            "limitations": ["Reported incidents are not a measure of visitor risk.",
                            "Current precinct boundaries and historical reporting may differ.",
                            "Zero counts do not prove a precinct was active throughout the period.",
                            "Precinct 116 opened in December 2024 from areas previously served by 105 and 113. Historical comparisons for these areas require caution."]}
