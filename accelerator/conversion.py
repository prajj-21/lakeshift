"""SQL conversion engine: SQLGlot transpilation + a deterministic rule pack.

SQLGlot handles syntax. On its own it silently passes through several constructs
that will not run on Databricks (CONNECT BY, SERIAL, JSONB, procedural bodies,
mis-translated FLATTEN, empty PARTITIONED BY ...). The rule pack inspects the
source text, the parsed AST and the generated output, then either remediates
deterministically (recorded as auto-fixed) or raises a finding.

Confidence is computed from findings only, so identical input always yields an
identical score. A high score means "no known incompatibilities were detected",
never "guaranteed to execute".
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect
from sqlglot.errors import ErrorLevel, ParseError

from .models import Finding, Platform, Severity, SqlObject
from .typemap import map_type

TARGET_DIALECT = "databricks"
SEVERITY_WEIGHT = {Severity.BLOCKER: 60, Severity.MANUAL: 25, Severity.REVIEW: 10, Severity.INFO: 2}
DISCLAIMER = ("Converted SQL has passed deterministic checks only. It is not guaranteed to execute "
              "or to return identical results; run it on the target and validate outputs.")

PROCEDURAL = re.compile(r"CREATE\s+(OR\s+REPLACE\s+)?(PROCEDURE|FUNCTION)\b", re.I)
LANGUAGE = re.compile(r"\bLANGUAGE\s+(\w+)", re.I)
DATE_FORMAT_FUNCS = re.compile(r"\b(FORMAT_DATE|FORMAT_TIMESTAMP|TO_VARCHAR|TO_CHAR)\s*\(", re.I)


@dataclass
class SqlMetrics:
    statements: int = 0
    joins: int = 0
    max_subquery_depth: int = 0
    window_functions: int = 0
    ctes: int = 0
    aggregates: int = 0
    case_expressions: int = 0
    referenced_tables: list[str] = field(default_factory=list)
    defined_objects: list[str] = field(default_factory=list)


@dataclass
class ConversionResult:
    name: str
    platform: Platform
    object_type: str
    original_sql: str
    converted_sql: str
    findings: list[Finding]
    metrics: SqlMetrics
    confidence: int
    status: str

    @property
    def unsupported(self) -> list[Finding]:
        return [f for f in self.findings if f.severity in (Severity.BLOCKER, Severity.MANUAL)]

    @property
    def manual_required(self) -> bool:
        return bool(self.unsupported)

    def summary_row(self) -> dict:
        counts = {s.value: sum(1 for f in self.findings if f.severity == s) for s in Severity}
        return {
            "object": self.name, "platform": self.platform.label, "object_type": self.object_type,
            "status": self.status, "confidence": self.confidence,
            "blockers": counts["BLOCKER"], "manual": counts["MANUAL"], "review": counts["REVIEW"],
            "auto_fixed": sum(1 for f in self.findings if f.auto_fixed),
            "manual_intervention_required": self.manual_required,
        }


# ----------------------------------------------------------------- helpers
def load_sql_objects(sql_dir) -> list[SqlObject]:
    from pathlib import Path
    objects = []
    for platform in Platform:
        folder = Path(sql_dir) / platform.value
        if not folder.exists():
            continue
        for path in sorted(folder.glob("*.sql")):
            text = path.read_text(encoding="utf-8")
            m = re.search(r"--\s*object_type:\s*(\w+)", text)
            objects.append(SqlObject(platform, path.stem, (m.group(1) if m else "QUERY").upper(), text,
                                     str(path.relative_to(Path(sql_dir)))))
    return objects


def _strip_comments(sql: str) -> str:
    return "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--")).strip()


def _select_depth(node: exp.Expression) -> int:
    depth, parent = 0, node.parent
    while parent is not None:
        if isinstance(parent, exp.Select):
            depth += 1
        parent = parent.parent
    return depth


def table_name(t: exp.Table) -> str:
    parts = [p for p in (t.catalog, t.db, t.name) if p]
    return ".".join(parts).lower()


def compute_metrics(trees: list[exp.Expression]) -> SqlMetrics:
    m = SqlMetrics(statements=len(trees))
    refs: set[str] = set()
    defined: set[str] = set()
    for tree in trees:
        if isinstance(tree, exp.Create):
            target = tree.this.this if isinstance(tree.this, exp.Schema) else tree.this
            if isinstance(target, exp.Table):
                defined.add(table_name(target))
        cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
        m.ctes += len(cte_names)
        m.joins += len(list(tree.find_all(exp.Join)))
        m.window_functions += len(list(tree.find_all(exp.Window)))
        m.aggregates += len(list(tree.find_all(exp.AggFunc)))
        m.case_expressions += len(list(tree.find_all(exp.Case)))
        for sel in tree.find_all(exp.Select):
            m.max_subquery_depth = max(m.max_subquery_depth, _select_depth(sel))
        for t in tree.find_all(exp.Table):
            name = table_name(t)
            if name and name.split(".")[-1] not in cte_names and t.name:
                refs.add(name)
    m.referenced_tables = sorted(refs - defined)
    m.defined_objects = sorted(defined)
    return m


def _procedural_tables(sql: str) -> list[str]:
    found = re.findall(r"(?:FROM|JOIN|INTO|UPDATE)\s+[`\"]?([\w\-]+(?:\.[\w\-]+){1,2})[`\"]?", sql, re.I)
    return sorted({f.lower() for f in found})


# ----------------------------------------------------------------- rule pack
def _ddl_type_pass(tree: exp.Expression, dialect: str, platform: Platform, findings: list[Finding]) -> None:
    """Map column types through the type engine and rewrite non-native ones."""
    for col in tree.find_all(exp.ColumnDef):
        kind = col.args.get("kind")
        if kind is None:
            continue
        native = kind.sql(dialect=dialect)
        mapping = map_type(platform, native)
        default_target = kind.sql(dialect=TARGET_DIALECT)
        upper = native.upper()
        if upper in ("SERIAL", "BIGSERIAL"):
            col.set("kind", exp.DataType.build("BIGINT", dialect=TARGET_DIALECT))
            identity = exp.ColumnConstraint(kind=exp.GeneratedAsIdentityColumnConstraint(this=False))
            col.set("constraints", [identity] + list(col.args.get("constraints") or []))
            findings.append(Finding("DDL_IDENTITY", Severity.INFO, f"{col.name}: {native} → BIGINT identity",
                                    "Identity columns must be BIGINT. After backfilling, run ALTER TABLE ... "
                                    "ALTER COLUMN ... SYNC IDENTITY so new values do not collide.", True))
            continue
        if mapping.target.upper() != default_target.upper() and mapping.verdict in ("REVIEW", "MANUAL", "COMPATIBLE"):
            try:
                col.set("kind", exp.DataType.build(mapping.target, dialect=TARGET_DIALECT))
            except Exception:
                pass
            findings.append(Finding(f"DDL_TYPE_{mapping.verdict}",
                                    Severity.REVIEW if mapping.verdict == "REVIEW" else
                                    Severity.MANUAL if mapping.verdict == "MANUAL" else Severity.INFO,
                                    f"{col.name}: {native} → {mapping.target}",
                                    mapping.note or "Mapped by the type engine.", True))
        elif mapping.verdict in ("REVIEW", "MANUAL"):
            findings.append(Finding(f"DDL_TYPE_{mapping.verdict}",
                                    Severity.REVIEW if mapping.verdict == "REVIEW" else Severity.MANUAL,
                                    f"{col.name}: {native} → {mapping.target}", mapping.note))
        elif mapping.verdict == "COMPATIBLE" and mapping.note:
            findings.append(Finding("DDL_TYPE_COMPATIBLE", Severity.INFO,
                                    f"{col.name}: {native} → {mapping.target}", mapping.note))


def _partition_pass(tree: exp.Expression, findings: list[Finding]) -> None:
    for prop in list(tree.find_all(exp.PartitionedByProperty)):
        target = prop.this
        cols = target.expressions if isinstance(target, exp.Schema) else [target]
        if any(not isinstance(c, (exp.Column, exp.Identifier)) for c in cols):
            expr_sql = ", ".join(c.sql() for c in cols)
            prop.pop()
            findings.append(Finding(
                "DDL_PARTITION_EXPR", Severity.REVIEW,
                f"Expression partitioning PARTITION BY {expr_sql} removed",
                "Use liquid clustering (CLUSTER BY) on the timestamp column, or add a generated date "
                "column and partition on it if partition pruning is required.", True))


def _ast_rules(tree: exp.Expression, sql: str, findings: list[Finding]) -> None:
    if list(tree.find_all(exp.Connect)):
        findings.append(Finding("CONNECT_BY", Severity.BLOCKER, "Hierarchical CONNECT BY query",
                                "Rewrite as WITH RECURSIVE (recent runtimes) or iterate levels in a notebook."))
    for w in tree.find_all(exp.With):
        if w.args.get("recursive"):
            findings.append(Finding("RECURSIVE_CTE", Severity.REVIEW, "Recursive CTE",
                                    "Supported only on recent Databricks runtimes; confirm the target "
                                    "runtime and check the recursion limit."))
    geo, unknown = set(), set()
    for fn in tree.find_all(exp.Anonymous):
        name = str(fn.this).upper()
        if name.startswith("ST_"):
            geo.add(name)
        elif name != "SYS_CONNECT_BY_PATH":
            unknown.add(name)
    for node in tree.find_all(exp.Func):
        cls = type(node).__name__
        if cls.startswith("St") and cls[2:3].isupper():
            geo.add(node.sql_name() if hasattr(node, "sql_name") else cls)
    if geo:
        findings.append(Finding("GEOSPATIAL_FUNC", Severity.REVIEW, "Geospatial functions: " + ", ".join(sorted(geo)),
                                "Needs a runtime with ST_ functions, or re-model with H3 functions."))
    for name in sorted(unknown):
        findings.append(Finding("UNKNOWN_FUNCTION", Severity.MANUAL, f"Function {name} is not recognised",
                                "Port it as a SQL/Python UDF in Unity Catalog or replace with built-ins."))
    json_nodes = [n for n in tree.walk() if type(n).__name__ in
                  ("JSONExtract", "JSONExtractScalar", "JSONBExtract", "JSONBExtractScalar")]
    if json_nodes:
        findings.append(Finding("JSON_PATH", Severity.REVIEW, f"{len(json_nodes)} JSON path/containment expression(s)",
                                "Path semantics differ (missing keys, type coercion, containment). "
                                "Compare results on sample data."))
    if any(isinstance(n, exp.ApproxTopK) for n in tree.walk()):
        findings.append(Finding("APPROX_TOP", Severity.REVIEW, "Approximate top-k aggregate",
                                "approx_top_k returns a different struct shape; update downstream consumers."))
    if list(tree.find_all(exp.Qualify)):
        findings.append(Finding("QUALIFY", Severity.INFO, "QUALIFY clause", "Supported natively on Databricks."))
    for d in tree.find_all(exp.Distinct):
        if d.args.get("on"):
            findings.append(Finding("DISTINCT_ON", Severity.REVIEW, "DISTINCT ON rewritten as ROW_NUMBER()",
                                    "Check tie-breaking: ORDER BY must be deterministic.", True))
    if list(tree.find_all(exp.Unnest)) or list(tree.find_all(exp.Explode)):
        findings.append(Finding("ARRAY_EXPLODE", Severity.INFO, "Array expansion converted to explode()",
                                "explode() drops NULL/empty arrays; use explode_outer() to keep rows."))


def _text_rules(sql: str, platform: Platform, findings: list[Finding]) -> None:
    if re.search(r"\bML\.\w+\s*\(", sql, re.I):
        findings.append(Finding("BQML", Severity.BLOCKER, "BigQuery ML function call",
                                "Re-implement with MLflow models served via ai_query() or a model serving endpoint."))
    if re.search(r"\bFLATTEN\s*\(", sql, re.I):
        findings.append(Finding("SF_FLATTEN", Severity.MANUAL, "LATERAL FLATTEN",
                                "SQLGlot's output is not valid here. Rewrite with explode()/variant_explode() "
                                "and map SEQ/KEY/VALUE columns by hand."))
    if DATE_FORMAT_FUNCS.search(sql):
        findings.append(Finding("DATE_FORMAT", Severity.REVIEW, "Date formatting pattern translated",
                                "Format tokens differ between engines; compare formatted output on sample dates."))
    if re.search(r"CREATE\s+TYPE\s+\w+\s+AS\s+ENUM", sql, re.I):
        findings.append(Finding("PG_ENUM", Severity.MANUAL, "PostgreSQL ENUM type",
                                "Removed from the DDL. Use STRING plus a CHECK (col IN (...)) constraint on the Delta table."))
    if re.search(r"\bUNIQUE\b", sql, re.I) and re.search(r"CREATE\s+(OR\s+REPLACE\s+)?TABLE", sql, re.I):
        findings.append(Finding("DDL_UNIQUE", Severity.REVIEW, "UNIQUE constraint dropped",
                                "Delta tables do not enforce UNIQUE. Add a duplicate check to validation "
                                "or a pipeline expectation.", True))
    if re.search(r"\bDEFAULT\b", sql, re.I) and re.search(r"CREATE\s+(OR\s+REPLACE\s+)?TABLE", sql, re.I):
        findings.append(Finding("DDL_DEFAULT", Severity.REVIEW, "Column DEFAULT values",
                                "Requires TBLPROPERTIES ('delta.feature.allowColumnDefaults' = 'supported')."))
    if re.search(r"PRIMARY\s+KEY|REFERENCES|FOREIGN\s+KEY", sql, re.I):
        findings.append(Finding("INFORMATIONAL_CONSTRAINTS", Severity.INFO, "Primary/foreign keys",
                                "Unity Catalog keys are informational and not enforced; validate integrity."))
    if re.search(r"@>|<@|\?\||\?&", sql):
        findings.append(Finding("JSONB_OPERATOR", Severity.MANUAL, "JSONB containment/existence operator",
                                "No Databricks equivalent. Rewrite with get_json_object()/from_json() comparisons."))
    if platform is Platform.POSTGRES and re.search(r"\bnow\(\)|current_timestamp", sql, re.I):
        findings.append(Finding("SESSION_TZ", Severity.INFO, "Time-of-day function",
                                "Result depends on the session time zone; set spark.sql.session.timeZone."))


def _score(findings: list[Finding]) -> tuple[int, str]:
    penalty = sum(SEVERITY_WEIGHT[f.severity] for f in findings if not (f.auto_fixed and f.severity == Severity.INFO))
    score = max(0, 100 - penalty)
    sev = {f.severity for f in findings if not f.auto_fixed or f.severity in (Severity.REVIEW, Severity.MANUAL)}
    if Severity.BLOCKER in sev:
        return min(score, 10), "BLOCKED"
    if Severity.MANUAL in sev:
        return min(score, 60), "MANUAL INTERVENTION"
    if Severity.REVIEW in sev:
        return min(score, 85), "NEEDS REVIEW"
    return score, "AUTO-CONVERTED"


# ----------------------------------------------------------------- public API
def convert_sql(sql: str, platform: Platform, name: str = "ad_hoc", object_type: str = "QUERY") -> ConversionResult:
    dialect = platform.value
    body = _strip_comments(sql)
    findings: list[Finding] = []

    if PROCEDURAL.search(body):
        lang = LANGUAGE.search(body)
        findings.append(Finding(
            "PROCEDURAL_CODE", Severity.BLOCKER,
            f"Stored procedure/function ({(lang.group(1) if lang else 'SQL scripting').upper()})",
            "Redesign as Databricks SQL scripting, a Python notebook or a Unity Catalog function, "
            "orchestrated by Lakeflow Jobs. Business logic must be re-tested."))
        metrics = SqlMetrics(statements=1, referenced_tables=_procedural_tables(body))
        conf, status = _score(findings)
        return ConversionResult(name, platform, "PROCEDURE", sql,
                                "-- Not converted: procedural code requires redesign.\n", findings, metrics, conf, status)

    _text_rules(body, platform, findings)
    # ENUM DDL is not expressible in Databricks; drop it so the remaining DDL can convert.
    body_for_parse = re.sub(r"CREATE\s+TYPE\s+\w+\s+AS\s+ENUM\s*\([^)]*\)\s*;", "", body, flags=re.I)

    try:
        trees = [t for t in sqlglot.parse(body_for_parse, read=dialect) if t is not None]
    except ParseError as exc:
        findings.append(Finding("PARSE_ERROR", Severity.BLOCKER, f"Could not parse as {platform.label}: "
                                f"{str(exc).splitlines()[0][:160]}", "Check the dialect or split the script."))
        conf, status = _score(findings)
        return ConversionResult(name, platform, object_type, sql, "", findings, SqlMetrics(), conf, status)

    metrics = compute_metrics(trees)
    outputs = []
    for tree in trees:
        if isinstance(tree, exp.Create):
            _ddl_type_pass(tree, dialect, platform, findings)
            _partition_pass(tree, findings)
        _ast_rules(tree, body, findings)
        gen = Dialect.get_or_raise(TARGET_DIALECT).generator(unsupported_level=ErrorLevel.IGNORE, pretty=True)
        out = gen.generate(tree)
        for msg in dict.fromkeys(gen.unsupported_messages):
            findings.append(Finding("SQLGLOT_UNSUPPORTED", Severity.MANUAL, msg, "Rewrite this expression by hand."))
        outputs.append(out)

    converted = ";\n\n".join(outputs) + (";" if outputs else "")
    try:
        sqlglot.parse(converted, read=TARGET_DIALECT)
    except ParseError:
        findings.append(Finding("OUTPUT_REPARSE", Severity.MANUAL, "Generated SQL does not re-parse as Databricks SQL",
                                "Inspect the converted statement by hand."))

    # De-duplicate identical findings (same rule + message).
    unique = list({(f.rule_id, f.message): f for f in findings}.values())
    conf, status = _score(unique)
    return ConversionResult(name, platform, object_type, sql, converted, unique, metrics, conf, status)


def convert_objects(objects: list[SqlObject]) -> list[ConversionResult]:
    return [convert_sql(o.sql, o.platform, o.name, o.object_type) for o in objects]


def generate_table_ddl(table, catalog: str = "lakehouse") -> str:
    """Databricks CREATE TABLE for a discovered table, driven by the type engine."""
    from .connectors.simulation import target_schema
    lines = []
    for c in table.columns:
        m = map_type(table.platform, c.native_type)
        if c.native_type.upper() in ("SERIAL", "BIGSERIAL"):
            col = f"  `{c.name.lower()}` BIGINT GENERATED BY DEFAULT AS IDENTITY"
        else:
            col = f"  `{c.name.lower()}` {m.target}"
        if not c.nullable:
            col += " NOT NULL"
        if m.verdict != "EXACT":
            col += f" COMMENT 'source: {c.native_type} ({m.verdict.lower()})'"
        lines.append(col)
    if table.primary_key:
        pk = ", ".join(f"`{k.lower()}`" for k in table.primary_key)
        lines.append(f"  CONSTRAINT pk_{table.name.lower()} PRIMARY KEY ({pk})")
    cluster = ""
    if table.est_prod_gb >= 10 and table.primary_key:
        cluster = f"\nCLUSTER BY ({', '.join(f'`{k.lower()}`' for k in table.primary_key[:2])})"
    return (f"CREATE TABLE IF NOT EXISTS {catalog}.{target_schema(table)}.{table.name.lower()} (\n"
            + ",\n".join(lines) + f"\n){cluster};")


# Published rule catalogue (rendered into docs/SQL_COMPATIBILITY_MATRIX.md).
RULE_CATALOG: list[tuple[str, str, str, str]] = [
    ("PROCEDURAL_CODE", "BLOCKER", "Stored procedures/functions (PL/pgSQL, JavaScript, BigQuery scripting)",
     "Redesign as Databricks SQL scripting, a notebook or a UC function; orchestrate with Lakeflow Jobs"),
    ("CONNECT_BY", "BLOCKER", "Oracle/Snowflake hierarchical CONNECT BY", "Rewrite as WITH RECURSIVE or iterate levels"),
    ("BQML", "BLOCKER", "BigQuery ML (ML.PREDICT …)", "MLflow model + ai_query() or a serving endpoint"),
    ("PARSE_ERROR", "BLOCKER", "SQL that does not parse in the declared dialect", "Fix the dialect or split the script"),
    ("SF_FLATTEN", "MANUAL", "Snowflake LATERAL FLATTEN (SQLGlot output is invalid)", "explode()/variant_explode()"),
    ("JSONB_OPERATOR", "MANUAL", "PostgreSQL @>, <@, ?|, ?& operators", "get_json_object()/from_json() comparisons"),
    ("UNKNOWN_FUNCTION", "MANUAL", "Functions SQLGlot does not recognise (UDFs)", "Port as a UC SQL/Python UDF"),
    ("PG_ENUM", "MANUAL", "CREATE TYPE … AS ENUM", "STRING + CHECK constraint (removed from converted DDL)"),
    ("SQLGLOT_UNSUPPORTED", "MANUAL", "Expressions SQLGlot reports as unsupported", "Rewrite by hand"),
    ("OUTPUT_REPARSE", "MANUAL", "Generated SQL that fails to re-parse as Databricks SQL", "Inspect by hand"),
    ("DDL_TYPE_MANUAL", "MANUAL", "Column types without a safe mapping (TIME, user-defined)", "Map explicitly"),
    ("GEOSPATIAL_FUNC", "REVIEW", "ST_* geography functions", "Runtime with ST functions, or H3"),
    ("JSON_PATH", "REVIEW", "JSON path extraction (->>, :path, JSON_VALUE)", "Compare results on samples"),
    ("RECURSIVE_CTE", "REVIEW", "WITH RECURSIVE", "Needs a recent runtime; check recursion limits"),
    ("DATE_FORMAT", "REVIEW", "FORMAT_DATE / TO_CHAR / TO_VARCHAR patterns", "Compare formatted output"),
    ("APPROX_TOP", "REVIEW", "APPROX_TOP_COUNT → approx_top_k", "Result struct differs; update consumers"),
    ("DISTINCT_ON", "REVIEW", "PostgreSQL DISTINCT ON (auto-rewritten to ROW_NUMBER)", "Ensure deterministic ORDER BY"),
    ("DDL_PARTITION_EXPR", "REVIEW", "BigQuery PARTITION BY DATE(col) (auto-removed)", "Liquid clustering or generated column"),
    ("DDL_UNIQUE", "REVIEW", "UNIQUE constraints (auto-removed; not supported)", "Duplicate checks in validation"),
    ("DDL_DEFAULT", "REVIEW", "Column DEFAULT values", "Enable delta.feature.allowColumnDefaults"),
    ("DDL_TYPE_REVIEW", "REVIEW", "JSON/VARIANT/GEOGRAPHY/CITEXT/INTERVAL columns (auto-mapped)", "See type matrix"),
    ("DDL_IDENTITY", "INFO", "SERIAL/BIGSERIAL (auto-rewritten to BIGINT identity)", "SYNC IDENTITY after backfill"),
    ("QUALIFY", "INFO", "QUALIFY clause", "Supported natively"),
    ("ARRAY_EXPLODE", "INFO", "UNNEST → explode()", "Use explode_outer() to keep empty arrays"),
    ("INFORMATIONAL_CONSTRAINTS", "INFO", "PRIMARY/FOREIGN KEY", "Informational in Unity Catalog"),
    ("SESSION_TZ", "INFO", "now()/current_timestamp", "Set spark.sql.session.timeZone"),
]
