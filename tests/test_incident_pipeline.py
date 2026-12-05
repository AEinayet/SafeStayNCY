"""Small synthetic integration check; results stay under work/, never assignment outputs."""
import json
import unittest
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
from src.config import ROOT
from src.incidents import build_incident_table
from scripts.download_incidents import FIELDS


class PipelineTests(unittest.TestCase):
    def test_cleaning_and_summary(self):
        folder = ROOT / "work/task1_test"
        folder.mkdir(parents=True, exist_ok=True)
        base = {"cmplnt_fr_dt": "2022-07-01T00:00:00", "addr_pct_cd": "1", "latitude": "1", "longitude": "1", "ofns_desc": "RAPE"}
        changes = [
            {}, {"ofns_desc": "PETIT LARCENY"}, {"ofns_desc": "UNRECOGNIZED"},
            {"cmplnt_num": "1"}, {"cmplnt_fr_dt": None},
            {"cmplnt_fr_dt": "2021-12-31T00:00:00"}, {"addr_pct_cd": None},
            {"addr_pct_cd": "999"}, {"latitude": None}, {"latitude": "50"},
        ]
        rows = [{**base, "source_row_id": f"r{i+1:02d}", "cmplnt_num": str(i+1), **change} for i, change in enumerate(changes)]
        pq.write_table(pa.Table.from_pylist(rows, schema=pa.schema([(f, pa.string()) for f in FIELDS])), folder / "part.parquet")
        manifest = {"complete": True, "source_expected_rows": 10, "downloaded_rows": 10,
                    "source": "SYNTHETIC TEST DATA", "finished_at": "test", "pages": [{"file": "part.parquet"}]}
        (folder / "manifest.json").write_text(json.dumps(manifest))
        geometry = {"features": [{"properties": {"precinct": "1"}, "geometry": {
            "type": "Polygon", "coordinates": [[[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]]]}}]}
        boundary = folder / "boundaries.geojson"
        boundary.write_text(json.dumps(geometry))
        summary = build_incident_table(folder, boundary, folder / "outputs")
        self.assertEqual(summary["clean_rows"], 3)
        self.assertEqual(summary["summary_rows"], 36)
        self.assertEqual(sorted(summary["category_totals"].values()), [1, 1, 1])
        counts = {s["stage"]: s["removed"] for s in summary["cleaning"]}
        for stage in ["duplicates_removed", "missing_or_invalid_dates_removed", "outside_date_range_removed",
                      "missing_or_invalid_precincts_removed", "unknown_precinct_codes_removed",
                      "missing_or_invalid_coordinates_removed", "outside_nyc_boundaries_removed"]:
            self.assertEqual(counts[stage], 1, stage)
        table = pq.read_table(folder / "outputs/neighbourhood_month.parquet").to_pandas()
        july = table[(table.year == 2022) & (table.month == 7)].iloc[0]
        self.assertEqual([july.top_offence_1, july.top_offence_2, july.top_offence_3], ["PETIT LARCENY", "RAPE", "UNRECOGNIZED"])


if __name__ == "__main__":
    unittest.main()
