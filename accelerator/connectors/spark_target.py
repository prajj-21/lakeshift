"""Databricks Delta target using the notebook's Spark session.

This is the recommended way to run the accelerator on Databricks Free Edition:
open notebooks/01_lakeshift_demo in a Git folder, and every migrated table lands
as a managed Delta table in Unity Catalog, then is validated against its source
with the same checks used locally.

Tables are written to ``<catalog>.<prefix><platform>_<schema>.<table>``, e.g.
``workspace.lakeshift_bigquery_retail.orders``.
"""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd

from ..models import TableInfo
from ..typemap import spark_storage_type
from .base import ConnectionStatus, ConnectorError, TargetConnector
from .simulation import target_schema


def _to_text(value):
    """Render a value as text that Spark's ANSI CAST accepts, or None."""
    try:
        if value is None or pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))          # '3.0' cannot be ANSI-cast to BIGINT
    if isinstance(value, (pd.Timestamp, datetime)):
        return pd.Timestamp(value).isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if hasattr(value, "item"):          # numpy scalars
        return _to_text(value.item())
    return str(value)


class SparkTarget(TargetConnector):
    name = "Databricks Delta (Unity Catalog)"
    quote_char = "`"

    def __init__(self, spark, catalog: str = "workspace", schema_prefix: str = "lakeshift_"):
        self.spark = spark
        self.catalog = catalog
        self.prefix = schema_prefix

    # ------------------------------------------------------------ naming
    def schema_for(self, table: TableInfo) -> str:
        return f"{self.prefix}{target_schema(table)}"

    def physical_name(self, table: TableInfo) -> str:
        return f"{self.q(self.catalog)}.{self.q(self.schema_for(table))}.{self.q(table.name.lower())}"

    def display_name(self, table: TableInfo) -> str:
        return f"{self.catalog}.{self.schema_for(table)}.{table.name.lower()}"

    # ------------------------------------------------------------ queries
    def run_query(self, sql: str) -> pd.DataFrame:
        try:
            return self.spark.sql(sql).toPandas()
        except Exception as exc:
            raise ConnectorError(f"Spark SQL failed: {type(exc).__name__}: {str(exc)[:300]}") from None

    def storage_type(self, databricks_type: str) -> str:
        return spark_storage_type(databricks_type)

    def test_connection(self) -> ConnectionStatus:
        try:
            cat = self.run_query("SELECT current_catalog() AS c").iloc[0]["c"]
            return ConnectionStatus(True, "live", f"Spark session ready (current catalog: {cat}).")
        except ConnectorError as exc:
            return ConnectionStatus(False, "live", str(exc))

    def table_exists(self, table: TableInfo) -> bool:
        try:
            return bool(self.spark.catalog.tableExists(self.display_name(table)))
        except Exception:
            return False

    def column_types(self, table: TableInfo) -> dict[str, str]:
        try:
            return {c: t.upper() for c, t in self.spark.table(self.display_name(table)).dtypes}
        except Exception as exc:
            raise ConnectorError(f"Cannot describe {self.display_name(table)}: {type(exc).__name__}") from None

    # ------------------------------------------------------------ load
    def load_table(self, table: TableInfo, df: pd.DataFrame, column_types: dict[str, str]) -> None:
        from pyspark.sql import functions as F
        from pyspark.sql.types import StringType, StructField, StructType

        names = list(column_types)
        rows = [tuple(_to_text(v) for v in rec) for rec in df[names].astype(object).itertuples(index=False, name=None)]
        schema = StructType([StructField(n, StringType(), True) for n in names])
        try:
            self.spark.sql(f"CREATE SCHEMA IF NOT EXISTS {self.q(self.catalog)}.{self.q(self.schema_for(table))}")
            sdf = self.spark.createDataFrame(rows, schema)
            typed = sdf.select([F.col(f"`{n}`").cast(column_types[n]).alias(n) for n in names])
            (typed.write.mode("overwrite").option("overwriteSchema", "true")
                  .saveAsTable(self.display_name(table)))
            self.spark.sql(f"COMMENT ON TABLE {self.physical_name(table)} IS "
                           f"'Migrated by Lakeshift from {table.platform.label} {table.fqn}'")
        except Exception as exc:
            raise ConnectorError(f"Delta load failed for {self.display_name(table)}: "
                                 f"{type(exc).__name__}: {str(exc)[:300]}") from None
