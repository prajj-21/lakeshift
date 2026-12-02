"""Deterministic migration assessment.

Every object accumulates complexity points from published rules (see RULES).
Points map to a complexity band, and the readiness score is derived from the
capped points of all objects. No randomness, no model calls: the same estate
always produces the same assessment, and every point is explained.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .conversion import ConversionResult
from .discovery import SourceInventory
from .models import Complexity, Severity
from .typemap import map_type

# Published scoring rules: (rule id, applies to, points, description)
RULES: list[tuple[str, str, str, str]] = [
    ("T1", "table", "+2 per column", "Column type needs semantic review (JSON, VARIANT, GEOGRAPHY, CITEXT, INTERVAL…)"),
    ("T2", "table", "+3 per column", "Column type needs manual mapping (user-defined, TIME…)"),
    ("T3", "table", "+1 / +2 / +3", "Estimated production size ≥ 10 GB / ≥ 100 GB / ≥ 500 GB"),
    ("T4", "table", "+1 / +2", "Referenced by ≥ 2 / ≥ 5 other objects (blast radius)"),
    ("T5", "table", "+1", "No primary key (record-level validation is harder)"),
    ("S1", "sql", "+6 per finding", "Blocker: procedural code, CONNECT BY, BigQuery ML…"),
    ("S2", "sql", "+3 per finding", "Manual intervention: unknown function, FLATTEN, JSONB operator…"),
    ("S3", "sql", "+1 per finding", "Semantic review: date formats, JSON paths, recursive CTE…"),
    ("S4", "sql", "+1 / +2", "Joins ≥ 2 / ≥ 4"),
    ("S5", "sql", "+1 / +2", "Nested subquery depth 1 / ≥ 2"),
    ("S6", "sql", "+1", "Three or more window functions"),
    ("S7", "sql", "+2", "References an object not found in the inventory"),
    ("B1", "band", "0–2 / 3–5 / ≥ 6", "LOW / MEDIUM / HIGH complexity"),
    ("R1", "readiness", "100 × (1 − mean(min(points, 10) / 10)) − 30 × (blocked objects / all objects)",
     "Migration readiness score, floored at 0; the blocked-share penalty keeps estate and platform scores comparable"),
    ("R2", "readiness", "≥ 75 / 50–74 / < 50", "Ready / Ready with remediation / Not ready"),
]


@dataclass
class ObjectAssessment:
    object_id: str
    name: str
    platform: str
    object_kind: str          # TABLE | VIEW | QUERY | PROCEDURE | DDL
    points: int
    complexity: Complexity
    blocked: bool
    reasons: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)

    def row(self) -> dict:
        return {"object_id": self.object_id, "name": self.name, "platform": self.platform,
                "kind": self.object_kind, "points": self.points, "complexity": self.complexity.value,
                "blocked": self.blocked, "reasons": "; ".join(self.reasons) or "No risk factors",
                "blockers": "; ".join(self.blockers)}


@dataclass
class AssessmentReport:
    objects: list[ObjectAssessment]
    readiness_score: int
    readiness_band: str
    by_platform: pd.DataFrame

    def df(self) -> pd.DataFrame:
        return pd.DataFrame([o.row() for o in self.objects])

    def get(self, object_id: str) -> ObjectAssessment | None:
        return next((o for o in self.objects if o.object_id == object_id), None)


def band(points: int) -> Complexity:
    return Complexity.LOW if points <= 2 else Complexity.MEDIUM if points <= 5 else Complexity.HIGH


def readiness(points: list[int], blocked: int) -> tuple[int, str]:
    if not points:
        return 0, "Not ready"
    mean_risk = sum(min(p, 10) / 10 for p in points) / len(points)
    score = max(0, round(100 * (1 - mean_risk) - 30 * blocked / len(points)))
    label = "Ready" if score >= 75 else "Ready with remediation" if score >= 50 else "Not ready"
    return score, label


def _inbound_counts(inv: SourceInventory, conversions: list[ConversionResult]) -> dict[str, int]:
    counts: dict[str, int] = {t.fqn: 0 for t in inv.tables}
    for t in inv.tables:
        for dep in t.depends_on:
            counts[dep] = counts.get(dep, 0) + 1
    for c in conversions:
        for ref in c.metrics.referenced_tables:
            fqn = inv.resolve_reference(c.platform, ref)
            if fqn:
                counts[fqn] = counts.get(fqn, 0) + 1
    return counts


def assess_table(t, inbound: int) -> ObjectAssessment:
    points, reasons = 0, []
    for c in t.columns:
        m = map_type(t.platform, c.native_type)
        if m.verdict == "REVIEW":
            points += 2
            reasons.append(f"T1 {c.name} {c.native_type}→{m.target} (+2)")
        elif m.verdict == "MANUAL":
            points += 3
            reasons.append(f"T2 {c.name} {c.native_type} needs mapping (+3)")
    gb = t.est_prod_gb
    size_pts = 3 if gb >= 500 else 2 if gb >= 100 else 1 if gb >= 10 else 0
    if size_pts:
        points += size_pts
        reasons.append(f"T3 {gb:,.0f} GB in production (+{size_pts})")
    dep_pts = 2 if inbound >= 5 else 1 if inbound >= 2 else 0
    if dep_pts:
        points += dep_pts
        reasons.append(f"T4 referenced by {inbound} objects (+{dep_pts})")
    if not t.primary_key:
        points += 1
        reasons.append("T5 no primary key (+1)")
    return ObjectAssessment(t.fqn, t.name, t.platform.label, "TABLE", points, band(points), False, reasons)


def assess_sql(c: ConversionResult, inv: SourceInventory) -> ObjectAssessment:
    points, reasons, blockers = 0, [], []
    for f in c.findings:
        if f.severity == Severity.BLOCKER:
            points += 6
            reasons.append(f"S1 {f.message} (+6)")
            blockers.append(f.message)
        elif f.severity == Severity.MANUAL:
            points += 3
            reasons.append(f"S2 {f.message} (+3)")
        elif f.severity == Severity.REVIEW:
            points += 1
            reasons.append(f"S3 {f.message} (+1)")
    m = c.metrics
    j = 2 if m.joins >= 4 else 1 if m.joins >= 2 else 0
    if j:
        points += j
        reasons.append(f"S4 {m.joins} joins (+{j})")
    d = 2 if m.max_subquery_depth >= 2 else 1 if m.max_subquery_depth == 1 else 0
    if d:
        points += d
        reasons.append(f"S5 subquery depth {m.max_subquery_depth} (+{d})")
    if m.window_functions >= 3:
        points += 1
        reasons.append(f"S6 {m.window_functions} window functions (+1)")
    missing = [r for r in m.referenced_tables if inv.resolve_reference(c.platform, r) is None]
    if missing:
        points += 2
        reasons.append(f"S7 unresolved: {', '.join(missing)} (+2)")
        blockers.append(f"Missing dependency: {', '.join(missing)}")
    blocked = any(f.severity == Severity.BLOCKER for f in c.findings)
    return ObjectAssessment(f"{c.platform.value}:{c.name}", c.name, c.platform.label, c.object_type,
                            points, band(points), blocked, reasons, blockers)


def assess(inv: SourceInventory, conversions: list[ConversionResult]) -> AssessmentReport:
    inbound = _inbound_counts(inv, conversions)
    objects = [assess_table(t, inbound.get(t.fqn, 0)) for t in inv.tables]
    objects += [assess_sql(c, inv) for c in conversions if c.object_type != "DDL"]
    score, label = readiness([o.points for o in objects], sum(o.blocked for o in objects))
    rows = []
    for platform in sorted({o.platform for o in objects}):
        sub = [o for o in objects if o.platform == platform]
        s, lab = readiness([o.points for o in sub], sum(o.blocked for o in sub))
        rows.append({"platform": platform, "objects": len(sub),
                     "low": sum(o.complexity == Complexity.LOW for o in sub),
                     "medium": sum(o.complexity == Complexity.MEDIUM for o in sub),
                     "high": sum(o.complexity == Complexity.HIGH for o in sub),
                     "blocked": sum(o.blocked for o in sub), "readiness": s, "band": lab})
    return AssessmentReport(objects, score, label, pd.DataFrame(rows))
