"""Data movement from source to target, in dependency order.

In simulation mode the target is a local DuckDB lakehouse. To make the
Validation Center meaningful in demos, a fixed, documented set of defects can be
injected (``LS_INJECT_DEMO_DEFECTS=true``, the default). Each mirrors a failure
seen on real migrations. Set it to ``false`` for a clean run where every table
should validate.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pandas as pd

from .connectors.base import ConnectorError, SourceConnector, TargetConnector
from .logging_utils import get_logger
from .models import TableInfo
from .normalize import to_landing
from .planner import PlanItem
from .typemap import map_type

log = get_logger("migration")


@dataclass(frozen=True)
class DemoDefect:
    table: str                # storage name in the simulation, e.g. "retail.order_items"
    scenario: str
    transform: Callable[[pd.DataFrame], pd.DataFrame] | None = None
    type_override: dict | None = None


def _drop_partition(df):      # a failed file/partition during bulk load
    return df[df["order_item_id"] % 541 != 0]


def _case_fold(df):           # CITEXT values normalised by an upstream export tool
    df = df.copy()
    mask = df["contact_id"] % 160 == 0
    df.loc[mask, "email"] = df.loc[mask, "email"].str.lower()
    return df


def _interval_nulls(df):      # INTERVAL values that failed to cast
    df = df.copy()
    df.loc[df["activity_id"] % 120 == 0, "duration"] = None
    return df


DEMO_DEFECTS = [
    DemoDefect("retail.order_items", "One extract file was skipped during bulk load", _drop_partition),
    DemoDefect("core.gl_transactions", "AMOUNT landed as DOUBLE instead of DECIMAL(18,2)",
               type_override={"AMOUNT": "DOUBLE"}),
    DemoDefect("public.contacts", "CITEXT emails were lower-cased by the export tool", _case_fold),
    DemoDefect("public.activities", "INTERVAL durations failed to cast and became NULL", _interval_nulls),
]
DEMO_DEFERRED = {"core.budgets": "Deferred to the next cut-over window (finance sign-off pending)"}


@dataclass
class MigrationRecord:
    object_id: str
    target: str
    status: str               # MIGRATED | SKIPPED | FAILED
    rows_loaded: int
    detail: str


def target_column_types(table: TableInfo, target: TargetConnector) -> dict[str, str]:
    return {c.name: target.storage_type(map_type(table.platform, c.native_type).target) for c in table.columns}


def migrate_tables(plan: list[PlanItem], tables: dict[str, TableInfo], sources: dict, target: TargetConnector,
                   inject_defects: bool = True) -> list[MigrationRecord]:
    defects = {d.table: d for d in DEMO_DEFECTS} if inject_defects else {}
    deferred = DEMO_DEFERRED if inject_defects else {}
    records = []
    for item in (i for i in plan if i.kind == "TABLE"):
        table = tables[item.object_id]
        tgt = target.display_name(table)
        if table.storage_table in deferred:
            records.append(MigrationRecord(item.object_id, tgt, "SKIPPED", 0, deferred[table.storage_table]))
            continue
        if item.priority == "BLOCKED":
            records.append(MigrationRecord(item.object_id, tgt, "SKIPPED", 0, "Blocked in plan"))
            continue
        source: SourceConnector = sources[table.platform]
        try:
            df = to_landing(source.fetch_rows(table, [c.name for c in table.columns], table.primary_key, None))
            types = target_column_types(table, target)
            detail = "Loaded"
            defect = defects.get(table.storage_table)
            if defect:
                if defect.transform:
                    df = defect.transform(df)
                if defect.type_override:
                    types.update(defect.type_override)
                detail = f"Loaded (demo scenario: {defect.scenario})"
            target.load_table(table, df, types)
            records.append(MigrationRecord(item.object_id, tgt, "MIGRATED", len(df), detail))
            log.info("table migrated", extra={"object": item.object_id, "rows": len(df)})
        except ConnectorError as exc:
            records.append(MigrationRecord(item.object_id, tgt, "FAILED", 0, str(exc)))
            log.error("table migration failed", extra={"object": item.object_id, "error": str(exc)})
    return records
