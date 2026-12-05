import os
import sys
import tempfile
from pathlib import Path
from pyspark.sql import SparkSession
from src.config import ROOT

def get_spark(name="SafeStay-Group47"):
    temp = ROOT / "work/tmp"
    temp.mkdir(parents=True, exist_ok=True)
    os.environ["TEMP"] = os.environ["TMP"] = str(temp)
    tempfile.tempdir = str(temp)
    java8 = Path(r"C:\Program Files\Java\jre-1.8")
    if java8.joinpath("bin/java.exe").exists():
        os.environ["JAVA_HOME"] = str(java8)
    os.environ["PYSPARK_PYTHON"] = sys.executable
    os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable
    os.environ.setdefault("SPARK_LOCAL_IP", "127.0.0.1")
    spark = (SparkSession.builder.master("local[2]").appName(name)
             .config("spark.driver.extraClassPath", str(ROOT / "libs/hadoop-bare-naked-local-fs-0.1.0.jar"))
             .config("spark.hadoop.fs.file.impl", "com.globalmentor.apache.hadoop.fs.BareLocalFileSystem")
             .config("spark.ui.enabled", "false")
             .config("spark.sql.shuffle.partitions", "2")
             .config("spark.sql.warehouse.dir", (ROOT / "work/warehouse").as_uri())
             .getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    return spark
