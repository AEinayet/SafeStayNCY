"""Task 1 ingestion: page the public API and save raw, selected columns as Parquet."""
import argparse
import calendar
import json
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

import pyarrow as pa
import pyarrow.parquet as pq

from src.config import ROOT, INCIDENT_URL
from src.data_api import DataAPI

WHERE = "cmplnt_fr_dt between '2022-01-01T00:00:00' and '2024-12-31T23:59:59'"
FIELDS = ["source_row_id", "cmplnt_num", "cmplnt_fr_dt", "addr_pct_cd", "ofns_desc",
          "ky_cd", "pd_desc", "latitude", "longitude", "boro_nm"]
SELECT = ":id as source_row_id," + ",".join(FIELDS[1:])


def download(max_months=36, workers=3):
    # Raw API payloads live under data/raw, so they cannot accidentally enter a submission cache.
    folder = ROOT / "data/raw/nyc_2022_2024"
    folder.mkdir(parents=True, exist_ok=True)
    api = DataAPI(folder / "api_responses")
    metadata_url = "https://data.cityofnewyork.us/api/views/qgea-i56i.json"
    snapshot_path = folder / "snapshot_start.json"
    if snapshot_path.exists():
        before = json.loads(snapshot_path.read_text(encoding="utf-8"))
    else:
        before = api.get(metadata_url)
        snapshot_path.write_text(json.dumps(before), encoding="utf-8")
    expected = int(api.get(INCIDENT_URL, {"$select": "count(*) as count", "$where": WHERE})[0]["count"])
    schema = pa.schema([(name, pa.string()) for name in FIELDS])
    total, pages, complete = 0, [], False
    (folder / "manifest.json").write_text(json.dumps({"complete": False, "status": "downloading", "source_expected_rows": expected}), encoding="utf-8")
    print(f"Source reports {expected:,} records in 2022-2024.", flush=True)
    def one_month(year, month):
        month_pages = []
        last_day = calendar.monthrange(year, month)[1]
        window = f"cmplnt_fr_dt between '{year}-{month:02d}-01T00:00:00' and '{year}-{month:02d}-{last_day}T23:59:59'"
        for index in range(1000):
            params = {"$select": SELECT, "$where": window, "$order": ":id ASC", "$limit": 50000, "$offset": index * 50000}
            rows = api.get(INCIDENT_URL, params)
            if not isinstance(rows, list):
                raise ValueError("Incident response must be a list")
            if not rows:
                return f"{year}-{month:02d}", month_pages
            table = pa.Table.from_pylist([{k: str(row[k]) if row.get(k) is not None else None for k in FIELDS} for row in rows], schema=schema)
            part = folder / f"part-{year}-{month:02d}-{index:03d}.parquet"
            pq.write_table(table, part, compression="snappy")
            month_pages.append({"file": part.name, "rows": len(rows), "offset": index * 50000, "month": f"{year}-{month:02d}"})
        raise RuntimeError("Month exceeded page safety limit")

    finished_months = []
    months = [(y, m) for y in range(2022, 2025) for m in range(1, 13)][:max_months]
    # Bound concurrency; the shared client spaces ALL network request starts by 1.1 seconds.
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(one_month, y, m) for y, m in months]
        for future in as_completed(futures):
            month, month_pages = future.result()
            finished_months.append(month)
            pages.extend(month_pages)
            total += sum(p["rows"] for p in month_pages)
            (folder / "manifest.json").write_text(json.dumps({"complete": False, "status": "downloading", "source_expected_rows": expected, "downloaded_rows": total, "pages": pages}), encoding="utf-8")
            print(f"{month} complete; {len(finished_months)}/36 months; {total:,}/{expected:,} records", flush=True)
    pages.sort(key=lambda p: p["file"])
    finished_months.sort()
    complete = len(finished_months) == 36
    after = api.get(metadata_url, refresh=True) if complete else before
    stable = before.get("rowsUpdatedAt") == after.get("rowsUpdatedAt")
    manifest = {"source": INCIDENT_URL, "where": WHERE, "selected_fields": FIELDS,
                "source_expected_rows": expected, "downloaded_rows": total,
                "pages": pages, "empty_terminal_page": complete, "verified_months": finished_months,
                "source_rows_updated_at_before": before.get("rowsUpdatedAt"),
                "source_rows_updated_at_after": after.get("rowsUpdatedAt"),
                "source_stable": stable,
                "complete": complete and total == expected and stable,
                "finished_at": datetime.now(timezone.utc).isoformat()}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if complete and not manifest["complete"]:
        raise RuntimeError("Download count or source version changed. Inspect manifest before processing; do not mix source versions.")
    print("Download complete." if manifest["complete"] else "Partial download only; do not submit as complete.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-months", type=int, default=36, choices=range(1, 37), help="Development-only limit; default is all 36 months")
    parser.add_argument("--workers", type=int, default=3, choices=range(1, 4), help="At most three requests in flight; all starts throttled")
    args = parser.parse_args()
    download(args.max_months, args.workers)
