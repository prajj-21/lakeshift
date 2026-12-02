# Databricks notebook source
# MAGIC %md
# MAGIC # Lakeshift: Cloud-to-Lakehouse Migration Accelerator
# MAGIC
# MAGIC This notebook runs the full migration lifecycle on **Databricks Free Edition** (or any workspace):
# MAGIC
# MAGIC 1. **Discover** three sample source estates: BigQuery retail, Snowflake finance and PostgreSQL CRM
# MAGIC 2. **Assess** complexity with transparent, deterministic scoring
# MAGIC 3. **Convert** 18 SQL scripts to Databricks SQL (SQLGlot + rule pack)
# MAGIC 4. **Plan** dependency-ordered migration waves
# MAGIC 5. **Migrate** 11 tables into **Unity Catalog Delta tables**
# MAGIC 6. **Validate** every table against its source (counts, schema, nulls, distincts, aggregates, checksum, keyed diff)
# MAGIC 7. **Report**: results saved as Delta tables plus a PDF and CSVs in a Unity Catalog volume
# MAGIC
# MAGIC Run it top to bottom with **Run all**. Serverless compute is enough.

# COMMAND ----------

# MAGIC %pip install -q -r ../requirements-databricks.txt

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace", "Unity Catalog catalog")
dbutils.widgets.text("schema_prefix", "lakeshift_", "Schema prefix for migrated tables")
dbutils.widgets.dropdown("demo_defects", "true", ["true", "false"], "Inject demo defect scenarios")

CATALOG = dbutils.widgets.get("catalog")
PREFIX = dbutils.widgets.get("schema_prefix")
DEFECTS = dbutils.widgets.get("demo_defects") == "true"
CONTROL_SCHEMA = f"{PREFIX}control"
print(f"Target catalog: {CATALOG} | table schemas: {PREFIX}<platform>_<schema> | results: {CONTROL_SCHEMA}")

# COMMAND ----------

import os
import sys
from dataclasses import replace

REPO_ROOT = os.path.abspath(os.path.join(os.getcwd(), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
# Working files (DuckDB sample sources, control DB) live on local disk, not the workspace filesystem.
os.environ["LS_DATA_DIR"] = "/tmp/lakeshift/data"
os.environ["LS_REPORT_DIR"] = "/tmp/lakeshift/reports"
os.environ["LS_SQL_DIR"] = os.path.join(REPO_ROOT, "sample_sql")
os.environ["LS_LOG_LEVEL"] = "WARNING"

from accelerator.config import load_settings
from accelerator.connectors.spark_target import SparkTarget
from accelerator.pipeline import run_pipeline

settings = replace(load_settings(), inject_demo_defects=DEFECTS)
target = SparkTarget(spark, catalog=CATALOG, schema_prefix=PREFIX)
print(target.test_connection().message)

# COMMAND ----------

# MAGIC %md ## Run the full pipeline into Unity Catalog

# COMMAND ----------

import time

t0 = time.time()
result = run_pipeline(settings, target=target)
a, m = result.assessment, result.monitoring
print(f"Finished in {time.time() - t0:,.0f}s")
print(f"Readiness score : {a.readiness_score}/100 ({a.readiness_band})")
print(f"Objects         : {m['total']} discovered | {m['converted']} converted | {m['migrated']} migrated | "
      f"{m['validated']} validated | {m['failed']} failed or blocked")
print(f"Completion      : {m['completion_pct']}% lifecycle-weighted, {m['strict_completion_pct']}% fully validated")

# COMMAND ----------

# MAGIC %md ## 1 · Source discovery

# COMMAND ----------

display(result.inventory.databases_df())

# COMMAND ----------

display(result.inventory.columns_df())

# COMMAND ----------

# MAGIC %md ## 2 · Migration assessment

# COMMAND ----------

display(a.by_platform)

# COMMAND ----------

display(a.df().sort_values("points", ascending=False))

# COMMAND ----------

# MAGIC %md ## 3 · SQL conversion

# COMMAND ----------

import pandas as pd

display(pd.DataFrame([c.summary_row() for c in result.conversions]))

# COMMAND ----------

import html as _html

def side_by_side(name: str) -> None:
    c = next(x for x in result.conversions if x.name == name)
    findings = "".join(f"<li><b>{f.severity.value}</b> {_html.escape(f.message)}"
                       f"{' <i>(auto-fixed)</i>' if f.auto_fixed else ''}</li>" for f in c.findings)
    displayHTML(f"""
    <h3 style="font-family:sans-serif">{c.platform.label} · {c.name} — {c.status} ({c.confidence}%)</h3>
    <div style="display:flex;gap:16px;font-family:monospace;font-size:12px">
      <pre style="flex:1;background:#f3f6f5;padding:12px;border-radius:6px">{_html.escape(c.original_sql.strip())}</pre>
      <pre style="flex:1;background:#e6f0ef;padding:12px;border-radius:6px">{_html.escape(c.converted_sql.strip())}</pre>
    </div><ul style="font-family:sans-serif;font-size:13px">{findings}</ul>
    <p style="font-family:sans-serif;font-size:12px;color:#5b6b78">Converted SQL passed deterministic checks only;
    it is not guaranteed to execute. Validate on the target.</p>""")

side_by_side("ddl_crm")

# COMMAND ----------

side_by_side("v_trial_balance")

# COMMAND ----------

# MAGIC %md ## 4 · Migration plan

# COMMAND ----------

from accelerator.planner import plan_df

display(plan_df(result.plan))

# COMMAND ----------

# MAGIC %md ## 5 · Data migrated into Unity Catalog (real Delta tables)

# COMMAND ----------

display(pd.DataFrame([x.__dict__ for x in result.migration]))

# COMMAND ----------

display(spark.sql(f"SHOW TABLES IN {CATALOG}.{PREFIX}snowflake_core"))

# COMMAND ----------

display(spark.sql(f"SELECT * FROM {CATALOG}.{PREFIX}bigquery_retail.orders LIMIT 20"))

# COMMAND ----------

display(spark.sql(f"DESCRIBE HISTORY {CATALOG}.{PREFIX}postgres_public.contacts"))

# COMMAND ----------

# MAGIC %md ## 6 · Validation against Delta tables

# COMMAND ----------

from accelerator.validation import checks_df, validation_df

display(validation_df(result.validations))

# COMMAND ----------

display(checks_df(result.validations))

# COMMAND ----------

failed = next((v for v in result.validations if v.status.value == "FAIL"), None)
if failed is not None:
    print(f"Record differences for {failed.object_id}:")
    display(pd.DataFrame(failed.examples))

# COMMAND ----------

# MAGIC %md ## 7 · Monitoring, recommendations and reports

# COMMAND ----------

display(pd.DataFrame([m]))
display(pd.DataFrame(result.recommendations))

# COMMAND ----------

from pyspark.sql.types import StringType, StructField, StructType

from accelerator.reporting import csv_exports, pdf_report

spark.sql(f"CREATE SCHEMA IF NOT EXISTS `{CATALOG}`.`{CONTROL_SCHEMA}`")
exports = csv_exports(result)
for name, df in exports.items():
    if df.empty:
        continue
    # Land everything as STRING: stable schema even for all-NULL columns; queries cast as needed.
    clean = df.astype(object).where(df.notna(), None).map(lambda v: None if v is None else str(v))
    schema = StructType([StructField(str(c), StringType(), True) for c in clean.columns])
    (spark.createDataFrame(clean.values.tolist(), schema).write.mode("overwrite")
         .option("overwriteSchema", "true").saveAsTable(f"{CATALOG}.{CONTROL_SCHEMA}.{name}"))
print(f"Saved {len(exports)} result tables to {CATALOG}.{CONTROL_SCHEMA}")
display(spark.sql(f"SHOW TABLES IN {CATALOG}.{CONTROL_SCHEMA}"))

# COMMAND ----------

spark.sql(f"CREATE VOLUME IF NOT EXISTS `{CATALOG}`.`{CONTROL_SCHEMA}`.reports")
vol = f"/Volumes/{CATALOG}/{CONTROL_SCHEMA}/reports"
with open(f"{vol}/lakeshift_executive_report.pdf", "wb") as fh:
    fh.write(pdf_report(result))
for name, df in exports.items():
    df.to_csv(f"{vol}/{name}.csv", index=False)
print(f"Executive PDF and {len(exports)} CSVs written to {vol}")
print("Open Catalog → workspace → lakeshift_control → Volumes → reports to download them.")

# COMMAND ----------

# MAGIC %md ## Optional · run the test suite on Databricks

# COMMAND ----------

import subprocess

out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", os.path.join(REPO_ROOT, "tests")],
                     capture_output=True, text=True, cwd=REPO_ROOT)
print(out.stdout[-3000:] or out.stderr[-3000:])
