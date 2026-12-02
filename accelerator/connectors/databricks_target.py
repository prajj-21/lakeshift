"""Optional Databricks target (works with Databricks Free Edition).

Uses ``databricks-sql-connector`` against a SQL warehouse. Free Edition
provides a serverless SQL warehouse and Unity Catalog, which is all this
connector needs. Limits to respect on Free Edition: small compute quotas and
daily usage caps, so loads here use modest batched INSERTs that suit demo-scale
data. For production volumes, stage files in a Unity Catalog volume and use
``COPY INTO`` or Auto Loader instead (documented in docs/TECHNICAL_DESIGN.md).

Set DATABRICKS_SERVER_HOSTNAME, DATABRICKS_HTTP_PATH and DATABRICKS_TOKEN.
"""
from __future__ import annotations

import pandas as pd

from ..config import DatabricksSettings
from ..models import TableInfo
from ..typemap import spark_storage_type
from .base import ConnectionStatus, ConnectorError, TargetConnector
from .simulation import target_schema

BATCH_ROWS = 500


class DatabricksTarget(TargetConnector):
    name = "Databricks SQL warehouse"
    quote_char = "`"

    def __init__(self, settings: DatabricksSettings):
        if not settings.configured:
            raise ConnectorError("Databricks is not configured. Set DATABRICKS_SERVER_HOSTNAME, "
                                 "DATABRICKS_HTTP_PATH and DATABRICKS_TOKEN.")
        self.s = settings

    def _connect(self):
        try:
            from databricks import sql
        except ImportError as exc:
            raise ConnectorError("Driver not installed. Run: pip install databricks-sql-connector") from exc
        try:
            return sql.connect(server_hostname=self.s.server_hostname, http_path=self.s.http_path,
                               access_token=self.s.token.reveal())
        except Exception as exc:
            raise ConnectorError(f"Could not connect to Databricks ({type(exc).__name__}).") from None

    def _execute(self, sql: str, params=None, fetch: bool = True) -> pd.DataFrame:
        with self._connect() as con, con.cursor() as cur:
            try:
                cur.execute(sql, params)
                if fetch and cur.description:
                    return pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])
                return pd.DataFrame()
            except Exception as exc:
                raise ConnectorError(f"Databricks statement failed: {type(exc).__name__}: {str(exc)[:200]}") from None

    def run_query(self, sql: str) -> pd.DataFrame:
        return self._execute(sql)

    def storage_type(self, databricks_type: str) -> str:
        return spark_storage_type(databricks_type)

    def test_connection(self) -> ConnectionStatus:
        try:
            self._execute("SELECT current_version().dbsql_version AS v")
            return ConnectionStatus(True, "live", f"Connected to {self.s.server_hostname}.")
        except ConnectorError as exc:
            return ConnectionStatus(False, "live", str(exc))

    def physical_name(self, table: TableInfo) -> str:
        return f"{self.q(self.s.catalog)}.{self.q(target_schema(table))}.{self.q(table.name.lower())}"

    def display_name(self, table: TableInfo) -> str:
        return f"{self.s.catalog}.{target_schema(table)}.{table.name.lower()}"

    def table_exists(self, table: TableInfo) -> bool:
        df = self._execute(
            f"SELECT COUNT(*) AS n FROM {self.q(self.s.catalog)}.information_schema.tables "
            f"WHERE table_schema = '{target_schema(table)}' AND table_name = '{table.name.lower()}'")
        return int(df.iloc[0]["n"]) > 0

    def load_table(self, table: TableInfo, df: pd.DataFrame, column_types: dict[str, str]) -> None:
        schema = f"{self.q(self.s.catalog)}.{self.q(target_schema(table))}"
        self._execute(f"CREATE SCHEMA IF NOT EXISTS {schema}", fetch=False)
        cols = ", ".join(f"{self.q(c)} {t}" for c, t in column_types.items())
        self._execute(f"CREATE OR REPLACE TABLE {self.physical_name(table)} ({cols})", fetch=False)
        names = list(column_types)
        placeholders = ", ".join(f"CAST(:p{i} AS {column_types[c]})" for i, c in enumerate(names))
        sql = f"INSERT INTO {self.physical_name(table)} VALUES ({placeholders})"
        records = df[names].astype(object).where(df[names].notna(), None).values.tolist()
        with self._connect() as con, con.cursor() as cur:
            for start in range(0, len(records), BATCH_ROWS):
                batch = [{f"p{i}": (None if v is None else str(v)) for i, v in enumerate(row)}
                         for row in records[start:start + BATCH_ROWS]]
                try:
                    cur.executemany(sql, batch)
                except Exception as exc:
                    raise ConnectorError(f"Load failed at row {start}: {type(exc).__name__}") from None
