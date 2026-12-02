"""Connector interfaces.

Source connectors expose metadata and data; target connectors accept loads and
answer the same profiling questions so validation can compare both sides with
identical, dialect-agnostic logic.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd

from ..models import Platform, TableInfo


class ConnectorError(RuntimeError):
    """Raised for connection or query failures. Messages never carry secrets."""


@dataclass
class ConnectionStatus:
    ok: bool
    mode: str            # "simulation" | "live"
    message: str


def quote_ident(name: str, quote: str = '"') -> str:
    return quote + name.replace(quote, quote * 2) + quote


class Profilable(ABC):
    """Anything validation can interrogate with portable SQL."""

    quote_char = '"'
    double_type = "DOUBLE"

    @abstractmethod
    def run_query(self, sql: str) -> pd.DataFrame: ...

    @abstractmethod
    def physical_name(self, table: TableInfo) -> str:
        """Return the fully-quoted name to use in SQL for this table."""

    def q(self, name: str) -> str:
        return quote_ident(name, self.quote_char)

    def column_types(self, table: TableInfo) -> dict[str, str]:
        """Physical column types as reported by the engine."""
        df = self.run_query(f"SELECT * FROM {self.physical_name(table)} LIMIT 0")
        return {c: str(t) for c, t in df.dtypes.items()}

    def profile(self, table: TableInfo, columns: list[str], numeric: list[str]) -> dict:
        parts = ["COUNT(*) AS row_count"]
        for i, c in enumerate(columns):
            parts.append(f"COUNT(*) - COUNT({self.q(c)}) AS n{i}")
            parts.append(f"COUNT(DISTINCT {self.q(c)}) AS d{i}")
        for j, c in enumerate(numeric):
            parts.append(f"SUM(CAST({self.q(c)} AS {self.double_type})) AS s{j}")
        row = self.run_query(f"SELECT {', '.join(parts)} FROM {self.physical_name(table)}").iloc[0]
        return {
            "row_count": int(row["row_count"]),
            "nulls": {c: int(row[f"n{i}"]) for i, c in enumerate(columns)},
            "distinct": {c: int(row[f"d{i}"]) for i, c in enumerate(columns)},
            "sums": {c: (None if pd.isna(row[f"s{j}"]) else float(row[f"s{j}"])) for j, c in enumerate(numeric)},
        }

    def fetch_rows(self, table: TableInfo, columns: list[str], order_by: list[str], limit: int | None) -> pd.DataFrame:
        cols = ", ".join(self.q(c) for c in columns)
        order = ", ".join(self.q(c) for c in order_by) if order_by else "1"
        lim = f" LIMIT {int(limit)}" if limit else ""
        return self.run_query(f"SELECT {cols} FROM {self.physical_name(table)} ORDER BY {order}{lim}")


class SourceConnector(Profilable):
    platform: Platform
    mode: str = "live"

    @abstractmethod
    def test_connection(self) -> ConnectionStatus: ...

    @abstractmethod
    def discover_tables(self) -> list[TableInfo]:
        """Return tables with columns, native types, keys and row counts."""

    def describe(self) -> dict:
        """Connection details that are safe to display (no secrets)."""
        return {"platform": self.platform.label, "mode": self.mode}


class TargetConnector(Profilable):
    name: str = "target"
    simulated: bool = False   # True when types are DuckDB approximations of Databricks types

    @abstractmethod
    def test_connection(self) -> ConnectionStatus: ...

    def storage_type(self, databricks_type: str) -> str:
        """Physical type this target uses for a mapped Databricks type."""
        return databricks_type

    def display_name(self, table: TableInfo) -> str:
        """Human-readable three-part name of the table in this target."""
        from .simulation import target_fqn
        return target_fqn(table)

    @abstractmethod
    def load_table(self, table: TableInfo, df: pd.DataFrame, column_types: dict[str, str]) -> None: ...

    @abstractmethod
    def table_exists(self, table: TableInfo) -> bool: ...
