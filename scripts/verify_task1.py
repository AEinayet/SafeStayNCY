"""Independent checks on saved handoff artifacts, using only small aggregate tables."""
import json
import pandas as pd
from src.config import ROOT

folder = ROOT / "outputs"
audit = json.loads((folder / "t1_audit.json").read_text(encoding="utf-8"))
table = pd.read_parquet(folder / "neighbourhood_month.parquet")
csv = pd.read_csv(folder / "neighbourhood_month.csv", dtype={"area_id": str})
pd.testing.assert_frame_equal(table.fillna(""), csv.fillna(""), check_dtype=False)
assert not table.duplicated(["area_id", "year", "month"]).any()
assert len(table) == audit["precincts_in_boundaries"] * 36 == audit["summary_rows"]
assert table.groupby("area_id").size().eq(36).all()
assert set(table.year) == {2022, 2023, 2024} and set(table.month) == set(range(1, 13))
assert table.total_incidents.sum() == audit["clean_rows"]
categories = ["persons_incidents", "property_incidents", "other_incidents"]
assert table[categories].sum(axis=1).eq(table.total_incidents).all()
assert (table[["total_incidents", *categories]] >= 0).all().all()
assert (table.top_offence_1_count >= table.top_offence_2_count).all()
assert (table.top_offence_2_count >= table.top_offence_3_count).all()
assert (table.top_offence_1_count <= table.total_incidents).all()
assert audit["download"]["downloaded_rows"] - sum(x["removed"] for x in audit["cleaning"]) == audit["clean_rows"]
mapping = pd.read_csv(folder / "t1_offence_mapping.csv")
assert mapping["count"].sum() == audit["clean_rows"]
assert mapping.groupby("category")["count"].sum().to_dict() == audit["category_totals"]
print("PASS: CSV/Parquet match, unique complete calendar, category totals, offence counts, and cleaning reconciliation.")
print("Incident totals by year:")
print(table.groupby("year").total_incidents.sum().to_string())
print("Zero-count precinct-months:", int(table.total_incidents.eq(0).sum()))
