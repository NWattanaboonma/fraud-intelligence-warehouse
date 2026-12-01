import importlib.util
import os
import sys
from pathlib import Path

import time

import pytest

os.environ["TZ"] = "UTC"
time.tzset()

PROJECT = Path(os.environ.get("PROJECT_DIR", Path(__file__).resolve().parents[1]))
DWH = PROJECT / "data" / "dwh"
sys.path.insert(0, str(PROJECT / "src" / "mining"))


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="session")
def spark():
    from pyspark.sql import SparkSession
    s = (SparkSession.builder.master("local[2]").appName("tests")
         .config("spark.ui.enabled", "false")
         .config("spark.sql.shuffle.partitions", "2")
         .config("spark.sql.session.timeZone", "UTC")
         .getOrCreate())
    s.sparkContext.setLogLevel("ERROR")
    yield s
    s.stop()


@pytest.fixture(scope="session")
def staging():
    return load_module("staging", PROJECT / "src" / "etl" / "01_staging.py")


@pytest.fixture(scope="session")
def build():
    return load_module("build_dwh", PROJECT / "src" / "etl" / "02_build_dwh.py")
