import importlib
import sys
from pathlib import Path
from src.config import ROOT
from src.spark_session import get_spark

def main():
    for name in ["pyspark", "pandas", "pyarrow", "streamlit", "requests", "dotenv", "scipy"]:
        importlib.import_module(name)
        print(f"OK: {name}", flush=True)
    print(f"Python: {sys.version.split()[0]}", flush=True)
    import pandas as pd
    frame = pd.read_csv(ROOT / "data/city_temperature.csv")
    ny = frame[(frame.City == "New York") & frame.Year.between(2020, 2024)]
    assert len(ny) == 1827, "Unexpected NYC temperature coverage"
    print("OK: 1,827 NYC temperature records, 2020-2024", flush=True)
    spark = get_spark("SafeStay-environment-check")
    try:
        # Exercise a Python worker, grouping, and Parquet I/O on synthetic data.
        frame = spark.createDataFrame([("1", 2022, 7, 2), ("1", 2022, 7, 3)],
                                     ["area_id", "year", "month", "total_incidents"])
        result = frame.groupBy("area_id", "year", "month").sum("total_incidents")
        assert result.first()[3] == 5
        path = ROOT / "work/environment_check.parquet"
        result.write.mode("overwrite").parquet(str(path))
        assert spark.read.parquet(str(path)).first()[3] == 5
        print("OK: Spark Python workers, aggregation, and Parquet write/read", flush=True)
    finally:
        spark.stop()

if __name__ == "__main__":
    main()
