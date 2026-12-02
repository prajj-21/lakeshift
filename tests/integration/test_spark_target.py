"""Runs the pipeline into a local Spark session with ANSI mode, as on Databricks serverless.

Skipped when PySpark/Java are unavailable, or when running inside Databricks
(where the notebook itself exercises the real Unity Catalog target).
"""
import os
import shutil
from dataclasses import replace

import pytest

pyspark = pytest.importorskip("pyspark")
pytestmark = pytest.mark.skipif(
    shutil.which("java") is None or "DATABRICKS_RUNTIME_VERSION" in os.environ,
    reason="needs local Java; on Databricks the notebook tests the real target")


@pytest.fixture(scope="module")
def spark(tmp_path_factory):
    from pyspark.sql import SparkSession
    wh = tmp_path_factory.mktemp("warehouse")
    s = (SparkSession.builder.master("local[2]").appName("lakeshift-tests")
         .config("spark.sql.ansi.enabled", "true").config("spark.sql.session.timeZone", "UTC")
         .config("spark.ui.enabled", "false").config("spark.sql.warehouse.dir", str(wh)).getOrCreate())
    s.sparkContext.setLogLevel("ERROR")
    yield s
    s.stop()


def test_spark_target_matches_local_verdicts(spark, settings, demo_result):
    from accelerator.connectors.spark_target import SparkTarget
    from accelerator.pipeline import run_pipeline
    r = run_pipeline(replace(settings, inject_demo_defects=True), target=SparkTarget(spark, catalog="spark_catalog"))
    spark_verdicts = {v.object_id: v.status.value for v in r.validations}
    local_verdicts = {v.object_id: v.status.value for v in demo_result.validations}
    reasons = {v.object_id: v.summary_row()["failure_reasons"] for v in r.validations
               if v.status.value != local_verdicts.get(v.object_id)}
    assert spark_verdicts == local_verdicts, f"Spark verdicts differ from local. Reasons: {reasons}"
    assert spark.sql("SHOW TABLES IN spark_catalog.lakeshift_bigquery_retail").count() == 4
