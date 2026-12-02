"""End-to-end orchestration: discover → assess → convert → plan → migrate →
validate → monitor. Used by the Streamlit app and the CLI alike."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .assessment import AssessmentReport, assess
from .config import AppSettings, load_settings
from .connectors.base import ConnectorError, SourceConnector, TargetConnector
from .connectors.registry import source_connector, target_connector
from .conversion import ConversionResult, convert_objects, generate_table_ddl, load_sql_objects
from .discovery import SourceInventory, discover
from .logging_utils import get_logger
from .migration import MigrationRecord, migrate_tables
from .models import CheckStatus, ObjectStatus, Platform
from .monitoring import StateStore, snapshot
from .planner import PlanItem, build_plan
from .validation import TableValidation, ValidationCheck, validate_table

log = get_logger("pipeline")


@dataclass
class PipelineResult:
    settings: AppSettings
    inventory: SourceInventory
    conversions: list[ConversionResult]
    assessment: AssessmentReport
    plan: list[PlanItem]
    table_ddl: dict[str, str]
    migration: list[MigrationRecord]
    validations: list[TableValidation]
    status: pd.DataFrame
    events: pd.DataFrame
    monitoring: dict
    target_name: str

    @property
    def recommendations(self) -> list[dict]:
        return recommendations(self)


def run_pipeline(settings: AppSettings | None = None, platforms: list[Platform] | None = None,
                 prefer_live: bool = False, prefer_databricks: bool = False,
                 target: TargetConnector | None = None,
                 sources: dict[Platform, SourceConnector] | None = None) -> PipelineResult:
    """Run every stage. ``target``/``sources`` may be injected (e.g. a SparkTarget in a notebook)."""
    settings = settings or load_settings()
    platforms = platforms or list(Platform)
    sources = sources or {p: source_connector(p, settings, prefer_live) for p in platforms}
    target = target or target_connector(settings, prefer_databricks, reset=True)
    state = StateStore(settings.data_dir / "control.duckdb", reset=True)

    sql_objects = load_sql_objects(settings.sql_dir)
    inv = discover(list(sources.values()), sql_objects)
    for t in inv.tables:
        state.set_status(t.fqn, "TABLE", t.platform.label, ObjectStatus.DISCOVERED)
    for o in inv.sql_objects:
        if o.object_type != "DDL":
            state.set_status(o.fqn, o.object_type, o.platform.label, ObjectStatus.DISCOVERED)

    conversions = convert_objects(inv.sql_objects)
    report = assess(inv, conversions)
    for o in report.objects:
        state.set_status(o.object_id, o.object_kind, o.platform, ObjectStatus.ASSESSED, o.complexity.value)

    table_ddl = {t.fqn: generate_table_ddl(t) for t in inv.tables}
    for t in inv.tables:
        state.set_status(t.fqn, "TABLE", t.platform.label, ObjectStatus.CONVERTED, "Delta DDL generated")
    for c in conversions:
        if c.object_type == "DDL":
            continue
        if c.status == "BLOCKED":
            state.set_status(f"{c.platform.value}:{c.name}", c.object_type, c.platform.label,
                             ObjectStatus.FAILED, "Blocked: " + "; ".join(f.message for f in c.unsupported))
        else:
            state.set_status(f"{c.platform.value}:{c.name}", c.object_type, c.platform.label,
                             ObjectStatus.CONVERTED, f"{c.status} ({c.confidence}%)")

    plan = build_plan(inv, conversions, report)
    tables = {t.fqn: t for t in inv.tables}
    migration = migrate_tables(plan, tables, sources, target, settings.inject_demo_defects)
    for m in migration:
        if m.status == "MIGRATED":
            state.set_status(m.object_id, "TABLE", tables[m.object_id].platform.label, ObjectStatus.MIGRATED, m.detail)
        elif m.status == "FAILED":
            state.set_status(m.object_id, "TABLE", tables[m.object_id].platform.label, ObjectStatus.FAILED, m.detail)

    validations = []
    for m in (m for m in migration if m.status == "MIGRATED"):
        t = tables[m.object_id]
        try:
            v = validate_table(t, sources[t.platform], target)
        except ConnectorError as exc:   # one bad table must not stop the run
            v = TableValidation(t.fqn, target.display_name(t), CheckStatus.FAIL,
                                [ValidationCheck("Validation run", CheckStatus.FAIL, "—", "—", str(exc))])
        validations.append(v)
        if v.status == CheckStatus.PASS:
            state.set_status(t.fqn, "TABLE", t.platform.label, ObjectStatus.VALIDATED, "All checks passed")
        elif v.status == CheckStatus.FAIL:
            state.set_status(t.fqn, "TABLE", t.platform.label, ObjectStatus.FAILED, v.summary_row()["failure_reasons"])
        else:
            state.set_status(t.fqn, "TABLE", t.platform.label, ObjectStatus.MIGRATED,
                             "Needs review: " + v.summary_row()["failure_reasons"])

    status = state.statuses()
    log.info("pipeline complete", extra={"objects": len(status), "validated": len(validations)})
    return PipelineResult(settings, inv, conversions, report, plan, table_ddl, migration, validations,
                          status, state.events(), snapshot(status), target.name)


def recommendations(r: PipelineResult) -> list[dict]:
    """Deterministic next steps derived from the results, highest impact first."""
    recs = []
    blocked = [c for c in r.conversions if c.status == "BLOCKED"]
    if blocked:
        recs.append({"priority": 1, "area": "Redesign",
                     "action": f"Redesign {len(blocked)} blocked object(s): " + ", ".join(c.name for c in blocked),
                     "why": "Procedural code, CONNECT BY and BigQuery ML have no automatic path to Databricks."})
    failed = [v for v in r.validations if v.status == CheckStatus.FAIL]
    if failed:
        recs.append({"priority": 2, "area": "Data quality",
                     "action": "Fix and re-load " + ", ".join(v.object_id for v in failed),
                     "why": "Validation found missing rows, changed values or NULLs introduced in transit."})
    review = [v for v in r.validations if v.status == CheckStatus.NEEDS_REVIEW]
    if review:
        recs.append({"priority": 3, "area": "Sign-off",
                     "action": "Decide on accepted differences for " + ", ".join(v.object_id for v in review),
                     "why": "Differences may be acceptable (e.g. decimal to double) but need an owner's decision."})
    manual = [c for c in r.conversions if c.status == "MANUAL INTERVENTION"]
    if manual:
        recs.append({"priority": 4, "area": "SQL conversion",
                     "action": f"Hand-edit {len(manual)} converted script(s): " + ", ".join(c.name for c in manual),
                     "why": "Unknown functions, FLATTEN and JSONB operators need manual rewrites."})
    p1 = [p for p in r.plan if p.priority == "P1"]
    if p1:
        recs.append({"priority": 5, "area": "Sequencing",
                     "action": f"Start wave 1 with {len(p1)} low-risk foundational object(s)",
                     "why": "They have no upstream dependencies, which unblocks later waves quickly."})
    skipped = [m for m in r.migration if m.status == "SKIPPED"]
    if skipped:
        recs.append({"priority": 6, "area": "Scheduling",
                     "action": "Schedule deferred loads: " + ", ".join(m.object_id for m in skipped),
                     "why": "; ".join(sorted({m.detail for m in skipped}))})
    recs.append({"priority": 7, "area": "Governance",
                 "action": "Register migrated tables in Unity Catalog with owners, tags and lineage",
                 "why": "Keys are informational in Unity Catalog; ownership makes validation sign-off accountable."})
    return recs
