"""Deterministic source-to-target data validation.

Aggregate checks are pushed down as portable SQL on both sides. Record-level
checks fetch rows ordered by primary key and hash a canonical text form of each
value, so decimals vs doubles or engine-specific timestamp formats do not cause
false failures. The checksum is order-independent (sum of 64-bit row hashes).

Verdicts per check: PASS, FAIL, or NEEDS REVIEW (difference that may be
acceptable but needs a human decision). Table verdict: any FAIL → FAIL; else any
NEEDS REVIEW → NEEDS REVIEW; else PASS.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

from .connectors.base import ConnectorError, SourceConnector, TargetConnector
from .logging_utils import get_logger
from .models import CheckStatus, TableInfo
from .normalize import landing_value
from .typemap import map_type

log = get_logger("validation")

RECORD_CAP = 250_000          # beyond this, record checks run on the first N keys and are marked sampled
EXACT_TOLERANCE = 1e-9        # relative difference treated as equal for floating sums
REVIEW_TOLERANCE = 1e-6       # relative difference that needs a human decision
MAX_EXAMPLES = 10


@dataclass
class ValidationCheck:
    check: str
    status: CheckStatus
    source: str
    target: str
    detail: str


@dataclass
class TableValidation:
    object_id: str
    target: str
    status: CheckStatus
    checks: list[ValidationCheck]
    examples: list[dict] = field(default_factory=list)

    def summary_row(self) -> dict:
        return {"object": self.object_id, "target": self.target, "status": self.status.value,
                "checks_passed": sum(c.status == CheckStatus.PASS for c in self.checks),
                "checks_failed": sum(c.status == CheckStatus.FAIL for c in self.checks),
                "needs_review": sum(c.status == CheckStatus.NEEDS_REVIEW for c in self.checks),
                "failure_reasons": " | ".join(f"{c.check}: {c.detail}" for c in self.checks
                                              if c.status != CheckStatus.PASS) or "—"}


# ----------------------------------------------------------------- helpers
def type_family(t: str) -> tuple[str, int | None, int | None]:
    u = t.upper()
    m = re.match(r"(DECIMAL|NUMERIC)\((\d+),\s*(\d+)\)", u)
    if m:
        return "decimal", int(m.group(2)), int(m.group(3))
    # Complex and text types first: "STRUCT<points: BIGINT>" must not look like an integer.
    if u.startswith(("VARCHAR", "STRING", "TEXT", "CHAR", "STRUCT", "ARRAY", "MAP", "VARIANT", "JSON")):
        return "string", None, None
    if u.startswith(("INT", "BIGINT", "SMALLINT", "TINYINT", "HUGEINT", "UBIGINT", "UINTEGER")):
        return "integer", None, None
    if u.startswith(("DOUBLE", "FLOAT", "REAL")):
        return "float", None, None
    if u.startswith("BOOL"):
        return "boolean", None, None
    if u.startswith("TIMESTAMP"):
        return "timestamp", None, None
    if u == "DATE":
        return "date", None, None
    if u in ("BLOB", "BINARY"):
        return "binary", None, None
    return u.lower(), None, None


def canonical(value, family: str | None = None) -> str:
    """Engine-neutral text form of a value. ``family`` is the column's mapped type family;
    it lets DATE columns compare equal whether a driver returns a date or a midnight timestamp."""
    value = landing_value(value)
    try:
        if value is None or pd.isna(value):     # None, NaN, NaT and pd.NA are all "missing"
            return "\\N"
    except (TypeError, ValueError):             # array-like values: fall through
        pass
    if family == "date" and isinstance(value, (pd.Timestamp, datetime, date, str)):
        return pd.Timestamp(value).date().isoformat()
    if family == "timestamp" and isinstance(value, (pd.Timestamp, datetime, date, str)):
        ts = pd.Timestamp(value)
        return (ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts).isoformat()
    if family == "boolean" and isinstance(value, str):
        return "true" if value.strip().lower() in ("true", "t", "1", "yes") else "false"
    if isinstance(value, (bool,)) or (hasattr(value, "dtype") and str(getattr(value, "dtype", "")) == "bool"):
        return "true" if bool(value) else "false"
    if isinstance(value, (int, float, Decimal)) or hasattr(value, "item"):
        try:
            # Quantise to 6 dp then strip trailing zeros: 3, 3.0 and 3.00 all become "3".
            text = format(Decimal(str(value)).quantize(Decimal("0.000001")).normalize(), "f")
            return "0" if text == "-0" else text
        except InvalidOperation:
            return str(value)
    if isinstance(value, (pd.Timestamp, datetime)):
        ts = pd.Timestamp(value)
        return (ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    return str(value)


def _row_hash(values: list[str]) -> int:
    return int.from_bytes(hashlib.sha256("\x1f".join(values).encode()).digest()[:8], "big")


def _rel_diff(a: float | None, b: float | None) -> float:
    if a is None and b is None:
        return 0.0
    if a is None or b is None:
        return float("inf")
    return abs(a - b) / max(abs(a), abs(b), 1e-12)


def _overall(checks: list[ValidationCheck]) -> CheckStatus:
    statuses = {c.status for c in checks}
    if CheckStatus.FAIL in statuses:
        return CheckStatus.FAIL
    if CheckStatus.NEEDS_REVIEW in statuses:
        return CheckStatus.NEEDS_REVIEW
    return CheckStatus.PASS


# ----------------------------------------------------------------- checks
def _schema_check(table: TableInfo, actual: dict[str, str], target: TargetConnector) -> ValidationCheck:
    problems, reviews = [], []
    actual_ci = {k.lower(): v for k, v in actual.items()}
    for c in table.columns:
        expected = target.storage_type(map_type(table.platform, c.native_type).target)
        got = actual_ci.get(c.name.lower())
        if got is None:
            problems.append(f"{c.name} missing")
            continue
        ef, ep, es = type_family(expected)
        af, ap, as_ = type_family(got)
        if ef == af == "decimal":
            if (as_ or 0) < (es or 0) or (ap or 0) - (as_ or 0) < (ep or 0) - (es or 0):
                problems.append(f"{c.name} narrowed {expected}→{got}")
        elif ef == "decimal" and af == "float":
            reviews.append(f"{c.name} {expected}→{got} (exact decimal became floating point)")
        elif ef != af:
            problems.append(f"{c.name} {expected}→{got}")
    extra = sorted(set(actual_ci) - {c.name.lower() for c in table.columns})
    if extra:
        reviews.append(f"unexpected columns: {', '.join(extra)}")
    status = CheckStatus.FAIL if problems else CheckStatus.NEEDS_REVIEW if reviews else CheckStatus.PASS
    return ValidationCheck("Schema compatibility", status, f"{len(table.columns)} columns", f"{len(actual)} columns",
                           "; ".join(problems + reviews) or "All column types compatible with the mapping")


def _record_checks(table, source, target, columns) -> tuple[list[ValidationCheck], list[dict]]:
    key = table.primary_key or columns
    src = source.fetch_rows(table, columns, key, RECORD_CAP)
    tgt = target.fetch_rows(table, columns, key, RECORD_CAP)
    sampled = len(src) >= RECORD_CAP

    by_name = {c.name: c for c in table.columns}
    families = [type_family(map_type(table.platform, by_name[c].native_type).target)[0] for c in columns]

    def index(df: pd.DataFrame) -> dict[tuple, list[str]]:
        df = df.astype(object)
        out = {}
        for rec in df.itertuples(index=False, name=None):
            canon = [canonical(v, f) for v, f in zip(rec, families)]
            out[tuple(canon[columns.index(k)] for k in key)] = canon
        return out

    s_idx, t_idx = index(src), index(tgt)
    s_sum = sum(_row_hash(v) for v in s_idx.values()) % 2**64
    t_sum = sum(_row_hash(v) for v in t_idx.values()) % 2**64
    checks = []
    if sampled:
        st = CheckStatus.NEEDS_REVIEW
        det = f"Computed on first {RECORD_CAP:,} keys only; run a pushed-down hash for the full table"
    else:
        st = CheckStatus.PASS if s_sum == t_sum else CheckStatus.FAIL
        det = "Order-independent SHA-256 row checksum matches" if st == CheckStatus.PASS else "Row content differs"
    checks.append(ValidationCheck("Checksum", st, f"{s_sum:016x}", f"{t_sum:016x}", det))

    missing = [k for k in s_idx if k not in t_idx]
    extra = [k for k in t_idx if k not in s_idx]
    changed = [k for k in s_idx if k in t_idx and s_idx[k] != t_idx[k]]
    examples = []
    for k in missing[:MAX_EXAMPLES]:
        examples.append({"key": ", ".join(k), "issue": "missing in target", "column": "—", "source": "row", "target": "—"})
    for k in extra[:MAX_EXAMPLES]:
        examples.append({"key": ", ".join(k), "issue": "unexpected in target", "column": "—", "source": "—", "target": "row"})
    for k in changed[:MAX_EXAMPLES]:
        for col, a, b in zip(columns, s_idx[k], t_idx[k]):
            if a != b:
                examples.append({"key": ", ".join(k), "issue": "value differs", "column": col,
                                 "source": a, "target": b})
    if not table.primary_key:
        st, det = CheckStatus.NEEDS_REVIEW, "No primary key; compared on all columns, so changed rows show as missing+extra"
    elif missing or extra or changed:
        st = CheckStatus.FAIL
        det = f"{len(missing)} missing, {len(extra)} unexpected, {len(changed)} changed (by {', '.join(key)})"
    else:
        st, det = CheckStatus.PASS, f"All {len(s_idx):,} keyed records identical"
    checks.append(ValidationCheck("Record comparison by key", st, f"{len(s_idx):,} keys", f"{len(t_idx):,} keys", det))
    return checks, examples


def validate_table(table: TableInfo, source: SourceConnector, target: TargetConnector) -> TableValidation:
    tgt_name = target.display_name(table)
    if not target.table_exists(table):
        return TableValidation(table.fqn, tgt_name, CheckStatus.FAIL,
                               [ValidationCheck("Target exists", CheckStatus.FAIL, "present", "absent",
                                                "Table not found in target")])
    checks: list[ValidationCheck] = []
    actual_types = target.column_types(table)
    columns = [c.name for c in table.columns]
    present = [c for c in columns if c.lower() in {k.lower() for k in actual_types}]

    checks.append(_schema_check(table, actual_types, target))
    numeric = [c.name for c in table.columns if c.name in present and
               type_family(map_type(table.platform, c.native_type).target)[0] in ("integer", "decimal", "float")
               and not c.is_primary_key]
    sp = source.profile(table, present, numeric)
    tp = target.profile(table, present, numeric)

    st = CheckStatus.PASS if sp["row_count"] == tp["row_count"] else CheckStatus.FAIL
    diff = tp["row_count"] - sp["row_count"]
    checks.append(ValidationCheck("Row count", st, f"{sp['row_count']:,}", f"{tp['row_count']:,}",
                                  "Counts match" if st == CheckStatus.PASS else
                                  f"{diff:+,} rows ({100 * diff / max(sp['row_count'], 1):+.2f}%)"))
    st = CheckStatus.PASS if len(columns) == len(actual_types) else CheckStatus.FAIL
    checks.append(ValidationCheck("Column count", st, str(len(columns)), str(len(actual_types)),
                                  "Counts match" if st == CheckStatus.PASS else "Column sets differ"))

    bad = {c: (sp["nulls"][c], tp["nulls"][c]) for c in present if sp["nulls"][c] != tp["nulls"][c]}
    checks.append(ValidationCheck("Null counts", CheckStatus.FAIL if bad else CheckStatus.PASS,
                                  f"{sum(sp['nulls'].values()):,} nulls", f"{sum(tp['nulls'].values()):,} nulls",
                                  "; ".join(f"{c}: {a:,}→{b:,}" for c, (a, b) in bad.items()) or "All columns match"))
    bad = {c: (sp["distinct"][c], tp["distinct"][c]) for c in present if sp["distinct"][c] != tp["distinct"][c]}
    checks.append(ValidationCheck("Distinct counts", CheckStatus.FAIL if bad else CheckStatus.PASS,
                                  f"{len(present)} columns", f"{len(present)} columns",
                                  "; ".join(f"{c}: {a:,}→{b:,}" for c, (a, b) in bad.items()) or "All columns match"))

    if numeric:
        worst, details = CheckStatus.PASS, []
        for c in numeric:
            d = _rel_diff(sp["sums"][c], tp["sums"][c])
            if d > REVIEW_TOLERANCE:
                worst = CheckStatus.FAIL
                details.append(f"SUM({c}) {sp['sums'][c]:,.2f}→{tp['sums'][c]:,.2f}")
            elif d > EXACT_TOLERANCE:
                worst = CheckStatus.NEEDS_REVIEW if worst == CheckStatus.PASS else worst
                details.append(f"SUM({c}) differs by {d:.1e} (floating-point)")
        checks.append(ValidationCheck("Aggregate totals", worst, f"{len(numeric)} numeric columns",
                                      f"{len(numeric)} numeric columns", "; ".join(details) or "All sums match"))
    else:
        checks.append(ValidationCheck("Aggregate totals", CheckStatus.PASS, "—", "—", "No non-key numeric columns"))

    examples: list[dict] = []
    try:
        rc, examples = _record_checks(table, source, target, present)
        checks.extend(rc)
    except ConnectorError as exc:
        checks.append(ValidationCheck("Checksum", CheckStatus.NEEDS_REVIEW, "—", "—", f"Could not run: {exc}"))
    result = TableValidation(table.fqn, tgt_name, _overall(checks), checks, examples)
    log.info("table validated", extra={"object": table.fqn, "status": result.status.value})
    return result


def validation_df(results: list[TableValidation]) -> pd.DataFrame:
    return pd.DataFrame([r.summary_row() for r in results])


def checks_df(results: list[TableValidation]) -> pd.DataFrame:
    return pd.DataFrame([{"object": r.object_id, **c.__dict__, "status": c.status.value}
                         for r in results for c in r.checks])
