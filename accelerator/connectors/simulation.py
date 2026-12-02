"""Local simulation: DuckDB-backed sources and a DuckDB 'lakehouse' target.

The simulated target mirrors Unity Catalog naming (``<catalog>.<schema>.<table>``)
by mapping each source schema to ``<platform>_<schema>`` inside one DuckDB file.
"""
from __future__ import annotations

import threading
from pathlib import Path

import duckdb
import pandas as pd

from ..models import ColumnInfo, ForeignKey, Platform, TableInfo
from ..sample_data.generator import CATALOG, SOURCE_DATABASE_LABEL, build_sample_sources, source_db_path
from ..typemap import duckdb_storage_type
from .base import ConnectionStatus, ConnectorError, SourceConnector, TargetConnector

TARGET_CATALOG = "lakehouse"


def target_schema(table: TableInfo) -> str:
    return f"{table.platform.value}_{table.schema}".lower().replace("-", "_")


def target_fqn(table: TableInfo) -> str:
    return f"{TARGET_CATALOG}.{target_schema(table)}.{table.name.lower()}"


class _DuckMixin:
    _path: Path
    _lock: threading.Lock

    def run_query(self, sql: str) -> pd.DataFrame:
        try:
            with self._lock:
                con = duckdb.connect(str(self._path), read_only=self._read_only)
                try:
                    return con.execute(sql).fetchdf()
                finally:
                    con.close()
        except duckdb.Error as exc:
            raise ConnectorError(f"Query failed on {self._path.name}: {exc}") from exc


class SimulationSourceConnector(_DuckMixin, SourceConnector):
    mode = "simulation"
    _read_only = True

    def __init__(self, platform: Platform, data_dir: Path, seed: int = 42):
        self.platform = platform
        build_sample_sources(data_dir, seed)
        self._path = source_db_path(data_dir, platform)
        self._lock = threading.Lock()

    def test_connection(self) -> ConnectionStatus:
        try:
            self.run_query("SELECT 1")
            return ConnectionStatus(True, self.mode, f"Local sample estate for {self.platform.label} is ready.")
        except ConnectorError as exc:
            return ConnectionStatus(False, self.mode, str(exc))

    def physical_name(self, table: TableInfo) -> str:
        schema, name = table.storage_table.split(".")
        return f"{self.q(schema)}.{self.q(name)}"

    def discover_tables(self) -> list[TableInfo]:
        tables = []
        for spec in (s for s in CATALOG if s.platform == self.platform):
            count = int(self.run_query(f"SELECT COUNT(*) AS n FROM {spec.storage_table}").iloc[0]["n"])
            tables.append(TableInfo(
                platform=spec.platform,
                database=spec.database,
                schema=spec.schema,
                name=spec.name,
                columns=[ColumnInfo(c.name, c.native_type, c.nullable, c.pk) for c in spec.columns],
                row_count=count,
                primary_key=[c.name for c in spec.columns if c.pk],
                foreign_keys=[ForeignKey(list(cols), ref, list(rcols)) for cols, ref, rcols in spec.fks],
                est_prod_rows=spec.est_prod_rows,
                est_prod_gb=spec.est_prod_gb,
                storage_table=spec.storage_table,
            ))
        return tables

    def describe(self) -> dict:
        return {"platform": self.platform.label, "mode": self.mode,
                "database": SOURCE_DATABASE_LABEL[self.platform], "store": self._path.name}


class LocalLakehouseTarget(_DuckMixin, TargetConnector):
    """A DuckDB file standing in for Databricks during local demos."""

    name = "Local lakehouse (DuckDB simulation)"
    simulated = True
    _read_only = False

    def __init__(self, data_dir: Path, reset: bool = False):
        self._path = data_dir / "target_lakehouse.duckdb"
        if reset and self._path.exists():
            self._path.unlink()
        self._lock = threading.Lock()

    def storage_type(self, databricks_type: str) -> str:
        return duckdb_storage_type(databricks_type)

    def test_connection(self) -> ConnectionStatus:
        try:
            self.run_query("SELECT 1")
            return ConnectionStatus(True, "simulation", "Local lakehouse target is ready.")
        except ConnectorError as exc:
            return ConnectionStatus(False, "simulation", str(exc))

    def physical_name(self, table: TableInfo) -> str:
        return f"{self.q(target_schema(table))}.{self.q(table.name.lower())}"

    def table_exists(self, table: TableInfo) -> bool:
        df = self.run_query(
            "SELECT COUNT(*) AS n FROM information_schema.tables "
            f"WHERE table_schema = '{target_schema(table)}' AND table_name = '{table.name.lower()}'"
        )
        return int(df.iloc[0]["n"]) > 0

    def column_types(self, table: TableInfo) -> dict[str, str]:
        df = self.run_query(
            "SELECT column_name, data_type FROM information_schema.columns "
            f"WHERE table_schema = '{target_schema(table)}' AND table_name = '{table.name.lower()}' "
            "ORDER BY ordinal_position"
        )
        return dict(zip(df["column_name"], df["data_type"]))

    def load_table(self, table: TableInfo, df: pd.DataFrame, column_types: dict[str, str]) -> None:
        schema = target_schema(table)
        cols = ", ".join(f"{self.q(c)} {t}" for c, t in column_types.items())
        try:
            with self._lock:
                con = duckdb.connect(str(self._path))
                try:
                    con.execute(f"CREATE SCHEMA IF NOT EXISTS {self.q(schema)}")
                    con.execute(f"CREATE OR REPLACE TABLE {self.physical_name(table)} ({cols})")
                    con.register("df_load", df)
                    select = ", ".join(f"CAST({self.q(c)} AS {t})" for c, t in column_types.items())
                    con.execute(f"INSERT INTO {self.physical_name(table)} SELECT {select} FROM df_load")
                    con.unregister("df_load")
                finally:
                    con.close()
        except duckdb.Error as exc:
            raise ConnectorError(f"Load failed for {target_fqn(table)}: {exc}") from exc
