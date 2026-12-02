"""Source discovery: builds the centralised inventory of tables, columns,
statistics and dependencies across every connected source."""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .connectors.base import SourceConnector
from .conversion import ConversionResult
from .logging_utils import get_logger
from .models import Platform, SqlObject, TableInfo
from .typemap import map_type

log = get_logger("discovery")


@dataclass
class SourceInventory:
    tables: list[TableInfo]
    sql_objects: list[SqlObject]
    connections: list[dict] = field(default_factory=list)

    # ------------------------------------------------------------ lookups
    def table(self, fqn: str) -> TableInfo:
        for t in self.tables:
            if t.fqn == fqn:
                return t
        raise KeyError(fqn)

    def resolve_reference(self, platform: Platform, ref: str) -> str | None:
        """Match a SQL table reference (1–3 parts) to a discovered table fqn."""
        parts = ref.lower().split(".")
        for t in self.tables:
            if t.platform != platform:
                continue
            full = t.fqn.lower().split(".")
            if full[-len(parts):] == parts:
                return t.fqn
        return None

    # ------------------------------------------------------------ frames
    def tables_df(self) -> pd.DataFrame:
        return pd.DataFrame([{
            "platform": t.platform.label, "database": t.database, "schema": t.schema, "table": t.name,
            "fqn": t.fqn, "columns": len(t.columns), "sample_rows": t.row_count,
            "est_prod_rows": t.est_prod_rows, "est_prod_gb": t.est_prod_gb,
            "primary_key": ", ".join(t.primary_key) or "—",
            "depends_on": ", ".join(t.depends_on) or "—",
        } for t in self.tables])

    def columns_df(self) -> pd.DataFrame:
        rows = []
        for t in self.tables:
            for c in t.columns:
                m = map_type(t.platform, c.native_type)
                rows.append({
                    "platform": t.platform.label, "table": t.fqn, "column": c.name,
                    "native_type": c.native_type, "databricks_type": m.target, "type_verdict": m.verdict,
                    "nullable": c.nullable, "primary_key": c.is_primary_key,
                    "null_count": c.null_count, "null_pct": (round(100 * c.null_count / t.row_count, 2)
                                                             if t.row_count and c.null_count is not None else None),
                    "distinct_count": c.distinct_count, "note": m.note,
                })
        return pd.DataFrame(rows)

    def dependencies_df(self, conversions: list[ConversionResult] | None = None) -> pd.DataFrame:
        rows = []
        for t in self.tables:
            for fk in t.foreign_keys:
                if fk.ref_table != t.fqn:
                    rows.append({"object": t.fqn, "depends_on": fk.ref_table, "kind": "foreign key",
                                 "platform": t.platform.label, "resolved": True})
        for conv in conversions or []:
            for ref in conv.metrics.referenced_tables:
                target = self.resolve_reference(conv.platform, ref)
                rows.append({"object": f"{conv.platform.value}:{conv.name}", "depends_on": target or ref,
                             "kind": "sql reference", "platform": conv.platform.label,
                             "resolved": target is not None})
        return pd.DataFrame(rows, columns=["object", "depends_on", "kind", "platform", "resolved"])

    def databases_df(self) -> pd.DataFrame:
        df = self.tables_df()
        if df.empty:
            return df
        objs = pd.Series([o.platform.label for o in self.sql_objects]).value_counts()
        agg = df.groupby(["platform", "database", "schema"]).agg(
            tables=("table", "count"), columns=("columns", "sum"),
            est_prod_rows=("est_prod_rows", "sum"), est_prod_gb=("est_prod_gb", "sum")).reset_index()
        agg["sql_objects"] = agg["platform"].map(objs).fillna(0).astype(int)
        return agg


def discover(connectors: list[SourceConnector], sql_objects: list[SqlObject], profile: bool = True) -> SourceInventory:
    tables: list[TableInfo] = []
    connections = []
    for conn in connectors:
        status = conn.test_connection()
        connections.append({**conn.describe(), "ok": status.ok, "message": status.message})
        if not status.ok:
            log.warning("source unavailable", extra={"platform": conn.platform.value, "reason": status.message})
            continue
        found = conn.discover_tables()
        if profile:
            for t in found:
                stats = conn.profile(t, [c.name for c in t.columns], [])
                for c in t.columns:
                    c.null_count = stats["nulls"][c.name]
                    c.distinct_count = stats["distinct"][c.name]
        tables.extend(found)
        log.info("discovered", extra={"platform": conn.platform.value, "tables": len(found)})
    platforms = {c.platform for c in connectors}
    objects = [o for o in sql_objects if o.platform in platforms]
    return SourceInventory(tables, objects, connections)
