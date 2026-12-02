"""Live source connectors.

Drivers are imported lazily, so the accelerator runs in simulation mode with
none of them installed. Credentials come only from environment-backed settings
and are never included in exceptions, logs or ``describe()`` output.

Free-access notes:
* PostgreSQL: any local or Docker instance (see docker-compose.yml).
* BigQuery: the BigQuery sandbox is free (no billing account) within quotas.
* Snowflake: requires an account; trial accounts work but are time-limited.
"""
from __future__ import annotations

import pandas as pd

from ..config import BigQuerySettings, PostgresSettings, SnowflakeSettings
from ..logging_utils import get_logger
from ..models import ColumnInfo, ForeignKey, Platform, TableInfo
from .base import ConnectionStatus, ConnectorError, SourceConnector

log = get_logger("connectors")


def _missing_driver(pkg: str) -> ConnectorError:
    return ConnectorError(f"Driver not installed. Run: pip install {pkg}")


# ---------------------------------------------------------------- PostgreSQL
class PostgresConnector(SourceConnector):
    platform = Platform.POSTGRES
    double_type = "DOUBLE PRECISION"

    def __init__(self, settings: PostgresSettings):
        if not settings.configured:
            raise ConnectorError("PostgreSQL is not configured. Set LS_PG_HOST, LS_PG_DATABASE and LS_PG_USER.")
        self.s = settings

    def _connect(self):
        try:
            import psycopg
        except ImportError as exc:
            raise _missing_driver("psycopg[binary]") from exc
        try:
            return psycopg.connect(host=self.s.host, port=self.s.port, dbname=self.s.database,
                                   user=self.s.user, password=self.s.password.reveal(), connect_timeout=10)
        except Exception as exc:  # driver-specific errors
            # Deliberately omit the exception text: some drivers echo the DSN.
            raise ConnectorError(f"Could not connect to PostgreSQL at {self.s.host}:{self.s.port} "
                                 f"({type(exc).__name__}).") from None

    def run_query(self, sql: str) -> pd.DataFrame:
        with self._connect() as con, con.cursor() as cur:
            try:
                cur.execute(sql)
                cols = [d.name for d in cur.description] if cur.description else []
                return pd.DataFrame(cur.fetchall(), columns=cols)
            except Exception as exc:
                raise ConnectorError(f"PostgreSQL query failed: {type(exc).__name__}: {exc}") from None

    def test_connection(self) -> ConnectionStatus:
        try:
            v = self.run_query("SELECT version() AS v").iloc[0]["v"]
            return ConnectionStatus(True, "live", f"Connected: {str(v)[:60]}")
        except ConnectorError as exc:
            return ConnectionStatus(False, "live", str(exc))

    def physical_name(self, table: TableInfo) -> str:
        return f"{self.q(table.schema)}.{self.q(table.name)}"

    def discover_tables(self) -> list[TableInfo]:
        schema = self.s.schema.replace("'", "''")
        cols = self.run_query(f"""
            SELECT c.table_name, c.column_name, c.is_nullable,
                   CASE WHEN c.column_default LIKE 'nextval(%%' AND c.data_type = 'integer' THEN 'SERIAL'
                        WHEN c.column_default LIKE 'nextval(%%' AND c.data_type = 'bigint' THEN 'BIGSERIAL'
                        WHEN c.data_type = 'USER-DEFINED' THEN c.udt_name
                        WHEN c.data_type = 'ARRAY' THEN ltrim(c.udt_name, '_') || '[]'
                        WHEN c.data_type = 'numeric' AND c.numeric_precision IS NOT NULL
                             THEN 'NUMERIC(' || c.numeric_precision || ',' || c.numeric_scale || ')'
                        ELSE upper(c.data_type) END AS native_type
            FROM information_schema.columns c
            JOIN information_schema.tables t
              ON t.table_schema = c.table_schema AND t.table_name = c.table_name AND t.table_type = 'BASE TABLE'
            WHERE c.table_schema = '{schema}' ORDER BY c.table_name, c.ordinal_position""")
        keys = self.run_query(f"""
            SELECT tc.table_name, tc.constraint_type, kcu.column_name,
                   ccu.table_name AS ref_table, ccu.column_name AS ref_column
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON kcu.constraint_name = tc.constraint_name AND kcu.table_schema = tc.table_schema
            LEFT JOIN information_schema.constraint_column_usage ccu
              ON ccu.constraint_name = tc.constraint_name AND tc.constraint_type = 'FOREIGN KEY'
            WHERE tc.table_schema = '{schema}' AND tc.constraint_type IN ('PRIMARY KEY', 'FOREIGN KEY')""")
        sizes = self.run_query(f"""
            SELECT c.relname AS table_name, GREATEST(c.reltuples, 0)::bigint AS est_rows,
                   pg_total_relation_size(c.oid) / 1e9 AS gb
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = '{schema}' AND c.relkind = 'r'""").set_index("table_name")
        out = []
        for tname, group in cols.groupby("table_name", sort=True):
            k = keys[keys.table_name == tname]
            pk = k[k.constraint_type == "PRIMARY KEY"].column_name.tolist()
            fks = [ForeignKey([r.column_name], f"{self.s.database}.{self.s.schema}.{r.ref_table}", [r.ref_column])
                   for r in k[k.constraint_type == "FOREIGN KEY"].itertuples()]
            row_count = int(self.run_query(f"SELECT COUNT(*) AS n FROM {self.q(schema)}.{self.q(tname)}").iloc[0]["n"])
            out.append(TableInfo(
                platform=self.platform, database=self.s.database, schema=self.s.schema, name=tname,
                columns=[ColumnInfo(r.column_name, r.native_type, r.is_nullable == "YES", r.column_name in pk)
                         for r in group.itertuples()],
                row_count=row_count, primary_key=pk, foreign_keys=fks,
                est_prod_rows=row_count,
                est_prod_gb=float(sizes.loc[tname, "gb"]) if tname in sizes.index else 0.0,
            ))
        log.info("discovered tables", extra={"platform": "postgres", "count": len(out)})
        return out

    def describe(self) -> dict:
        return {"platform": "PostgreSQL", "mode": "live", "host": self.s.host,
                "database": self.s.database, "schema": self.s.schema, "user": self.s.user}


# ---------------------------------------------------------------- BigQuery
class BigQueryConnector(SourceConnector):
    platform = Platform.BIGQUERY
    quote_char = "`"
    double_type = "FLOAT64"

    def __init__(self, settings: BigQuerySettings):
        if not settings.configured:
            raise ConnectorError("BigQuery is not configured. Set LS_BQ_PROJECT and LS_BQ_DATASET.")
        self.s = settings
        try:
            from google.cloud import bigquery
        except ImportError as exc:
            raise _missing_driver("google-cloud-bigquery db-dtypes") from exc
        self._client = bigquery.Client(project=settings.project)

    def run_query(self, sql: str) -> pd.DataFrame:
        try:
            return self._client.query(sql).to_dataframe()
        except Exception as exc:
            raise ConnectorError(f"BigQuery query failed: {type(exc).__name__}") from None

    def test_connection(self) -> ConnectionStatus:
        try:
            self.run_query("SELECT 1 AS ok")
            return ConnectionStatus(True, "live", f"Connected to project {self.s.project}.")
        except ConnectorError as exc:
            return ConnectionStatus(False, "live", str(exc))

    def physical_name(self, table: TableInfo) -> str:
        return f"`{table.database}.{table.schema}.{table.name}`"

    def discover_tables(self) -> list[TableInfo]:
        ds = f"`{self.s.project}.{self.s.dataset}`"
        cols = self.run_query(f"SELECT table_name, column_name, is_nullable, data_type "
                              f"FROM {ds}.INFORMATION_SCHEMA.COLUMNS ORDER BY table_name, ordinal_position")
        sizes = self.run_query(f"SELECT table_id, row_count, size_bytes FROM {ds}.__TABLES__").set_index("table_id")
        try:
            keys = self.run_query(f"""
                SELECT k.table_name, tc.constraint_type, k.column_name, c.table_name AS ref_table,
                       c.column_name AS ref_column
                FROM {ds}.INFORMATION_SCHEMA.KEY_COLUMN_USAGE k
                JOIN {ds}.INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc USING (constraint_name)
                LEFT JOIN {ds}.INFORMATION_SCHEMA.CONSTRAINT_COLUMN_USAGE c
                  ON c.constraint_name = k.constraint_name AND tc.constraint_type = 'FOREIGN KEY'""")
        except ConnectorError:
            keys = pd.DataFrame(columns=["table_name", "constraint_type", "column_name", "ref_table", "ref_column"])
        out = []
        for tname, group in cols.groupby("table_name", sort=True):
            k = keys[keys.table_name == tname]
            pk = k[k.constraint_type == "PRIMARY KEY"].column_name.tolist()
            rows = int(sizes.loc[tname, "row_count"]) if tname in sizes.index else 0
            out.append(TableInfo(
                platform=self.platform, database=self.s.project, schema=self.s.dataset, name=tname,
                columns=[ColumnInfo(r.column_name, r.data_type, r.is_nullable == "YES", r.column_name in pk)
                         for r in group.itertuples()],
                row_count=rows, primary_key=pk,
                foreign_keys=[ForeignKey([r.column_name], f"{self.s.project}.{self.s.dataset}.{r.ref_table}",
                                         [r.ref_column]) for r in k[k.constraint_type == "FOREIGN KEY"].itertuples()],
                est_prod_rows=rows,
                est_prod_gb=float(sizes.loc[tname, "size_bytes"]) / 1e9 if tname in sizes.index else 0.0,
            ))
        return out

    def describe(self) -> dict:
        return {"platform": "BigQuery", "mode": "live", "project": self.s.project, "dataset": self.s.dataset,
                "credentials": "Application Default Credentials" if not self.s.credentials_path else "service account file"}


# ---------------------------------------------------------------- Snowflake
class SnowflakeConnector(SourceConnector):
    platform = Platform.SNOWFLAKE

    def __init__(self, settings: SnowflakeSettings):
        if not settings.configured:
            raise ConnectorError("Snowflake is not configured. Set LS_SF_ACCOUNT, LS_SF_USER, "
                                 "LS_SF_PASSWORD and LS_SF_DATABASE.")
        self.s = settings

    def _connect(self):
        try:
            import snowflake.connector
        except ImportError as exc:
            raise _missing_driver("snowflake-connector-python[pandas]") from exc
        try:
            return snowflake.connector.connect(account=self.s.account, user=self.s.user,
                                               password=self.s.password.reveal(), warehouse=self.s.warehouse,
                                               database=self.s.database, schema=self.s.schema, login_timeout=15)
        except Exception as exc:
            raise ConnectorError(f"Could not connect to Snowflake account {self.s.account} "
                                 f"({type(exc).__name__}).") from None

    def run_query(self, sql: str) -> pd.DataFrame:
        con = self._connect()
        try:
            cur = con.cursor()
            cur.execute(sql)
            cols = [d[0] for d in cur.description] if cur.description else []
            return pd.DataFrame(cur.fetchall(), columns=cols)
        except ConnectorError:
            raise
        except Exception as exc:
            raise ConnectorError(f"Snowflake query failed: {type(exc).__name__}") from None
        finally:
            con.close()

    def test_connection(self) -> ConnectionStatus:
        try:
            v = self.run_query("SELECT CURRENT_VERSION() AS V").iloc[0, 0]
            return ConnectionStatus(True, "live", f"Connected to Snowflake {v}.")
        except ConnectorError as exc:
            return ConnectionStatus(False, "live", str(exc))

    def physical_name(self, table: TableInfo) -> str:
        return f"{self.q(table.database)}.{self.q(table.schema)}.{self.q(table.name)}"

    def discover_tables(self) -> list[TableInfo]:
        schema = self.s.schema.replace("'", "''")
        cols = self.run_query(f"""
            SELECT c.TABLE_NAME, c.COLUMN_NAME, c.IS_NULLABLE,
                   CASE WHEN c.DATA_TYPE = 'NUMBER' THEN 'NUMBER(' || c.NUMERIC_PRECISION || ',' || c.NUMERIC_SCALE || ')'
                        ELSE c.DATA_TYPE END AS NATIVE_TYPE
            FROM INFORMATION_SCHEMA.COLUMNS c WHERE c.TABLE_SCHEMA = '{schema}'
            ORDER BY c.TABLE_NAME, c.ORDINAL_POSITION""")
        sizes = self.run_query(f"SELECT TABLE_NAME, ROW_COUNT, BYTES FROM INFORMATION_SCHEMA.TABLES "
                               f"WHERE TABLE_SCHEMA = '{schema}' AND TABLE_TYPE = 'BASE TABLE'").set_index("TABLE_NAME")
        pks = self.run_query(f"SHOW PRIMARY KEYS IN SCHEMA {self.q(self.s.database)}.{self.q(self.s.schema)}")
        fks = self.run_query(f"SHOW IMPORTED KEYS IN SCHEMA {self.q(self.s.database)}.{self.q(self.s.schema)}")
        out = []
        for tname, group in cols.groupby("TABLE_NAME", sort=True):
            if tname not in sizes.index:
                continue  # views
            pk = pks[pks["table_name"] == tname]["column_name"].tolist() if len(pks) else []
            tfk = fks[fks["fk_table_name"] == tname] if len(fks) else fks
            out.append(TableInfo(
                platform=self.platform, database=self.s.database, schema=self.s.schema, name=tname,
                columns=[ColumnInfo(r.COLUMN_NAME, r.NATIVE_TYPE, r.IS_NULLABLE == "YES", r.COLUMN_NAME in pk)
                         for r in group.itertuples()],
                row_count=int(sizes.loc[tname, "ROW_COUNT"] or 0), primary_key=pk,
                foreign_keys=[ForeignKey([r["fk_column_name"]],
                                         f"{r['pk_database_name']}.{r['pk_schema_name']}.{r['pk_table_name']}",
                                         [r["pk_column_name"]]) for _, r in tfk.iterrows()],
                est_prod_rows=int(sizes.loc[tname, "ROW_COUNT"] or 0),
                est_prod_gb=float(sizes.loc[tname, "BYTES"] or 0) / 1e9,
            ))
        return out

    def describe(self) -> dict:
        return {"platform": "Snowflake", "mode": "live", "account": self.s.account, "user": self.s.user,
                "warehouse": self.s.warehouse, "database": self.s.database, "schema": self.s.schema}
