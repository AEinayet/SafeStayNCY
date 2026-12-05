"""Task 1: Spark cleaning, offence classification, monthly aggregation.
Run after ingestion: python -m src.incidents
"""
import json
from datetime import datetime, timezone
from pyspark import StorageLevel
from pyspark.sql import functions as F, Window
from src.config import ROOT
from src.precinct_geometry import prepare_precincts, locate_precinct
from src.spark_session import get_spark

PERSONS = [
    "ASSAULT 3 & RELATED OFFENSES", "FELONY ASSAULT", "HARRASSMENT 2",
    "HOMICIDE-NEGLIGENT,UNCLASSIFIED", "HOMICIDE-NEGLIGENT,UNCLASSIFIE", "HOMICIDE-NEGLIGENT-VEHICLE",
    "KIDNAPPING", "KIDNAPPING & RELATED OFFENSES", "KIDNAPPING AND RELATED OFFENSES",
    "MURDER & NON-NEGL. MANSLAUGHTER", "RAPE", "ROBBERY", "SEX CRIMES",
    "OFFENSES AGAINST THE PERSON", "CHILD ABANDONMENT", "CHILD ABANDONMENT/NON SUPPORT", "ENDAN WELFARE INCOMP",
    "CHILD ABANDONMENT/NON SUPPORT 1", "FELONY SEX CRIMES", "OFFENSES RELATED TO CHILDREN",
]
PROPERTY = [
    "BURGLARY", "CRIMINAL MISCHIEF & RELATED OF", "CRIMINAL MISCHIEF & RELATED OFFENSES",
    "GRAND LARCENY", "GRAND LARCENY OF MOTOR VEHICLE", "PETIT LARCENY",
    "PETIT LARCENY OF MOTOR VEHICLE", "POSSESSION OF STOLEN PROPERTY",
    "POSSESSION OF STOLEN PROPERTY 5", "ARSON", "THEFT-FRAUD", "THEFT OF SERVICES",
    "OTHER OFFENSES RELATED TO THEFT", "OTHER OFFENSES RELATED TO THEF",
    "FRAUDS", "FRAUDULENT ACCOSTING", "FORGERY", "CRIMINAL TRESPASS",
    "OFFENSES INVOLVING FRAUD", "JOSTLING", "BURGLAR'S TOOLS",
    "UNAUTHORIZED USE OF A VEHICLE", "UNAUTHORIZED USE OF A VEHICLE 3 (UUV)",
]


def category_expression():
    return (F.when(F.col("offence").isin(PERSONS), F.lit("crimes against persons"))
            .when(F.col("offence").isin(PROPERTY), F.lit("crimes against property"))
            .otherwise(F.lit("other")))


def build_incident_table(raw_folder=None, boundary_path=None, outputs=None):
    raw_folder = raw_folder or ROOT / "data/raw/nyc_2022_2024"
    manifest = json.loads((raw_folder / "manifest.json").read_text(encoding="utf-8"))
    if not manifest["complete"]:
        raise ValueError("Finish scripts.download_incidents before processing.")
    boundary_path = boundary_path or ROOT / "data/boundaries/nyc_precincts.geojson"
    boundaries = json.loads(boundary_path.read_text(encoding="utf-8"))
    prepared = prepare_precincts(boundaries)
    boundary_retrieved_at = "See boundary cache metadata"
    for cached in (ROOT / "cache/task1").glob("*.json"):
        record = json.loads(cached.read_text(encoding="utf-8"))
        if "y76i-bdw7" in record.get("url", "") and record.get("status") == 200:
            boundary_retrieved_at = record["retrieved_at"]
    valid_areas = sorted(prepared, key=int)
    spark = get_spark("SafeStay-Task1")
    ledger, current = [], None
    outputs = outputs or ROOT / "outputs"
    outputs.mkdir(parents=True, exist_ok=True)

    def stage(frame, label, before=None):
        nonlocal current
        frame = frame.persist(StorageLevel.DISK_ONLY)
        count = frame.count()
        ledger.append({"stage": label, "before": before, "after": count,
                       "removed": 0 if before is None else before - count})
        print(f"{label}: {count:,} remain" + (f"; {before-count:,} removed" if before is not None else ""), flush=True)
        if current is not None:
            current.unpersist()
        current = frame
        return frame, count

    try:
        paths = [str(raw_folder / page["file"]) for page in manifest["pages"]]
        raw, n = stage(spark.read.parquet(*paths), "downloaded")
        assert n == manifest["source_expected_rows"] == manifest["downloaded_rows"]
        assert raw.select("source_row_id").distinct().count() == n, "Duplicate source IDs across API pages"
        fingerprint = F.sha2(F.to_json(F.struct(*[F.col(c) for c in raw.columns if c != "source_row_id"]), options={"ignoreNullFields": "false"}), 256)
        key = F.when(F.length(F.trim("cmplnt_num")) > 0, F.concat(F.lit("id:"), F.trim("cmplnt_num"))).otherwise(F.concat(F.lit("row:"), fingerprint))
        dedup = raw.withColumn("report_key", key).withColumn("_row", F.row_number().over(Window.partitionBy("report_key").orderBy(F.col("source_row_id").asc())))
        clean, n = stage(dedup.filter("_row = 1").drop("_row"), "duplicates_removed", n)
        clean = clean.withColumn("incident_date", F.to_date(F.col("cmplnt_fr_dt").substr(1, 10), "yyyy-MM-dd"))
        clean, n = stage(clean.filter(F.col("incident_date").isNotNull()), "missing_or_invalid_dates_removed", n)
        clean, n = stage(clean.filter(F.col("incident_date").between("2022-01-01", "2024-12-31")), "outside_date_range_removed", n)
        clean = clean.withColumn("_area_number", F.col("addr_pct_cd").cast("double"))
        area_valid = F.col("_area_number").isNotNull() & (~F.isnan("_area_number")) & (F.col("_area_number") == F.floor("_area_number"))
        clean, n = stage(clean.filter(area_valid).withColumn("area_id", F.col("_area_number").cast("int").cast("string")), "missing_or_invalid_precincts_removed", n)
        clean, n = stage(clean.filter(F.col("area_id").isin(valid_areas)), "unknown_precinct_codes_removed", n)
        clean = clean.withColumn("lat", F.col("latitude").cast("double")).withColumn("lon", F.col("longitude").cast("double"))
        valid_coords = (F.col("lat").isNotNull() & F.col("lon").isNotNull() & ~F.isnan("lat") & ~F.isnan("lon")
                        & F.col("lat").between(-90, 90) & F.col("lon").between(-180, 180)
                        & ~((F.col("lat") == 0) & (F.col("lon") == 0)))
        clean, n = stage(clean.filter(valid_coords), "missing_or_invalid_coordinates_removed", n)
        spatial = spark.sparkContext.broadcast(prepared)
        locate = F.udf(lambda x, y, area: locate_precinct(x, y, area, spatial.value), "string")
        clean = clean.withColumn("coordinate_precinct", locate("lon", "lat", "area_id"))
        clean, n = stage(clean.filter(F.col("coordinate_precinct").isNotNull()), "outside_nyc_boundaries_removed", n)
        mismatch_count = clean.filter(F.col("area_id") != F.col("coordinate_precinct")).count()
        clean = (clean.withColumn("year", F.year("incident_date")).withColumn("month", F.month("incident_date"))
                 .withColumn("offence", F.when((F.length(F.trim("ofns_desc")) > 0) & ~F.upper(F.trim("ofns_desc")).isin("(NULL)", "NULL"), F.upper(F.trim("ofns_desc"))).otherwise(F.lit("UNKNOWN")))
                 .withColumn("category", category_expression()))
        keys = ["area_id", "year", "month"]
        counts = clean.groupBy(*keys).agg(F.count("*").alias("total_incidents"),
            F.sum(F.when(F.col("category") == "crimes against persons", 1).otherwise(0)).alias("persons_incidents"),
            F.sum(F.when(F.col("category") == "crimes against property", 1).otherwise(0)).alias("property_incidents"),
            F.sum(F.when(F.col("category") == "other", 1).otherwise(0)).alias("other_incidents"))
        offences = clean.groupBy(*keys, "offence").count()
        ranked = offences.withColumn("rank", F.row_number().over(Window.partitionBy(*keys).orderBy(F.desc("count"), F.asc("offence")))).filter("rank <= 3")
        top = ranked.groupBy(*keys).agg(*[
            expression for i in range(1, 4) for expression in (
                F.max(F.when(F.col("rank") == i, F.col("offence"))).alias(f"top_offence_{i}"),
                F.max(F.when(F.col("rank") == i, F.col("count"))).alias(f"top_offence_{i}_count"))])
        calendar = spark.createDataFrame([(a, y, m) for a in valid_areas for y in range(2022, 2025) for m in range(1, 13)], "area_id string, year int, month int")
        count_columns = ["total_incidents", "persons_incidents", "property_incidents", "other_incidents"]
        result = (calendar.join(counts, keys, "left").join(top, keys, "left")
                  .fillna(0, subset=count_columns + [f"top_offence_{i}_count" for i in range(1, 4)])
                  .withColumn("neighbourhood", F.concat(F.lit("Precinct "), F.col("area_id")))
                  .select("area_id", "neighbourhood", "year", "month", *count_columns,
                          *[c for i in range(1, 4) for c in (f"top_offence_{i}", f"top_offence_{i}_count")])
                  .orderBy(F.col("area_id").cast("int"), "year", "month").cache())
        assert result.count() == len(valid_areas) * 36
        assert result.select(*keys).distinct().count() == len(valid_areas) * 36
        assert result.agg(F.sum("total_incidents")).first()[0] == n
        assert result.filter("total_incidents != persons_incidents + property_incidents + other_incidents").count() == 0
        result.coalesce(1).write.mode("overwrite").parquet(str(outputs / "neighbourhood_month.parquet"))
        result.toPandas().to_csv(outputs / "neighbourhood_month.csv", index=False)
        mapping = clean.groupBy("offence", "category").count().orderBy("category", "offence").toPandas()
        mapping.to_csv(outputs / "t1_offence_mapping.csv", index=False)
        dates = clean.agg(F.min("incident_date"), F.max("incident_date")).first()
        observed_areas = clean.select("area_id").distinct().count()
        summary = {
            "group": 47, "city": "New York", "generated_at": datetime.now(timezone.utc).isoformat(),
            "source": manifest["source"], "download": manifest,
            "boundary_source": "https://data.cityofnewyork.us/resource/y76i-bdw7.geojson",
            "boundary_retrieved_at": boundary_retrieved_at,
            "cleaning": ledger, "clean_rows": n, "precincts_in_boundaries": len(valid_areas),
            "precincts_with_clean_incidents": observed_areas,
            "date_min": str(dates[0]), "date_max": str(dates[1]),
            "summary_rows": len(valid_areas) * 36,
            "coordinate_precinct_disagrees_with_reported": mismatch_count,
            "category_totals": {row["category"]: row["count"] for row in clean.groupBy("category").count().collect()},
        }
        (outputs / "t1_audit.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        text = ["SafeStay - Group 47 - Task 1 - New York", f"Generated UTC: {summary['generated_at']}",
                f"Source: {manifest['source']}", f"Download completed UTC: {manifest['finished_at']}",
                f"Boundary source: y76i-bdw7; retrieved UTC: {boundary_retrieved_at}",
                f"API pages: {len(manifest['pages'])}; empty terminal page verified; source rows: {manifest['source_expected_rows']:,}",
                "Selected columns exclude all demographic fields. Raw Parquet and response payloads are local only.", "", "Sequential cleaning counts:"]
        text += [f"{row['stage']}: before={row['before']}; removed={row['removed']:,}; after={row['after']:,}" for row in ledger]
        text += ["", f"Clean records: {n:,}", f"Date range: {dates[0]} through {dates[1]}",
                 f"Precincts with incidents: {observed_areas}; boundary precincts: {len(valid_areas)}",
                 f"Summary rows: {len(valid_areas)*36}", f"Coordinate/reported precinct mismatches retained: {mismatch_count:,}",
                 "", "Method and limitations:",
                 "Duplicate key is complaint number; absent numbers use an exact selected-field SHA-256 fingerprint. Keep the lowest source row ID deterministically, not an assumed newest version.",
                 "Dates were filtered by the API before ingestion. Invalid/missing date counts refer only to the retrieved scope, not the entire historic dataset.",
                 "Coordinates must be globally valid, nonzero, and inside the union of current precinct polygons. Ray casting handles MultiPolygons, holes, and boundary points.",
                 "Use the report's precinct for aggregation. Coordinate discrepancies are counted, not silently reassigned; current boundaries may differ from 2022-2024 boundaries.",
                 "Offence mapping is a documented team rule, not an official NYPD legal taxonomy. Robbery is persons because it involves force/threat; harassment and sexual offences are persons. Theft, damage, fraud and trespass are property. All remaining descriptions, including unknowns, are other.",
                 "The complete observed offence-to-category mapping and retained counts are in t1_offence_mapping.csv.",
                 "Top offences sort by count descending, then name ascending. Missing ranks are null with count zero.",
                 "Calendar includes all 36 months per current precinct. Zero means no retained reports in this extract, not proof that a precinct existed or reported consistently in that month. Precinct creation/boundary changes affect comparisons.",
                 "Reported incident counts are not per-capita rates or estimates of a visitor's personal risk.",
                 "Validation passed: source IDs unique, download equals source count, source timestamp stable, summary keys unique, category sums and grand total reconcile.",
                 "", "Category totals:", json.dumps(summary["category_totals"], indent=2)]
        (outputs / "t1_summary.txt").write_text("\n".join(text) + "\n", encoding="utf-8")
        print(f"Task 1 complete: {n:,} clean incidents; {len(valid_areas)*36:,} summary rows.", flush=True)
        return summary
    finally:
        if current is not None:
            current.unpersist()
        spark.stop()


if __name__ == "__main__":
    build_incident_table()
