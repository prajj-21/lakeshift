-- Databricks notebook source
-- MAGIC %md
-- MAGIC # Lakeshift results in Databricks SQL
-- MAGIC Run `01_lakeshift_demo` first. These queries read the Delta result tables, and each one makes a good
-- MAGIC visualization or a tile on an AI/BI dashboard.

-- COMMAND ----------

SELECT platform, readiness, band, low, medium, high, blocked
FROM workspace.lakeshift_control.readiness_by_platform
ORDER BY readiness DESC;

-- COMMAND ----------

SELECT status, COUNT(*) AS tables
FROM workspace.lakeshift_control.validation_summary
GROUP BY status ORDER BY tables DESC;

-- COMMAND ----------

SELECT object, platform, status, CAST(confidence AS INT) AS confidence
FROM workspace.lakeshift_control.conversion_results
ORDER BY CAST(confidence AS INT);

-- COMMAND ----------

SELECT CAST(wave AS INT) AS wave, priority, COUNT(*) AS objects, SUM(CAST(effort_hours AS INT)) AS effort_hours
FROM workspace.lakeshift_control.migration_plan
GROUP BY ALL ORDER BY wave, priority;

-- COMMAND ----------

SELECT object, `check`, status, detail
FROM workspace.lakeshift_control.validation_checks
WHERE status <> 'PASS';
