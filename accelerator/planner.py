"""Migration planner: dependency waves, priorities, blockers, effort and validation needs.

Ordering is a topological sort grouped into waves (Kahn's algorithm by levels),
so an object is only scheduled after everything it depends on. Within a wave,
tables come before views, views before queries, procedures last; lower
complexity first; then name. Ties are broken alphabetically, so the plan is
fully deterministic. Effort figures are planning heuristics, not commitments.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import pandas as pd

from .assessment import AssessmentReport
from .conversion import ConversionResult
from .discovery import SourceInventory
from .models import Complexity

KIND_ORDER = {"TABLE": 0, "VIEW": 1, "QUERY": 2, "PROCEDURE": 3}
COMPLEXITY_ORDER = {Complexity.LOW: 0, Complexity.MEDIUM: 1, Complexity.HIGH: 2}
EFFORT_HOURS = {  # (kind group, complexity) → engineering hours, heuristic
    ("TABLE", Complexity.LOW): 2, ("TABLE", Complexity.MEDIUM): 6, ("TABLE", Complexity.HIGH): 16,
    ("SQL", Complexity.LOW): 1, ("SQL", Complexity.MEDIUM): 4, ("SQL", Complexity.HIGH): 12,
}
BLOCKER_HOURS = 24


@dataclass
class PlanItem:
    sequence: int
    wave: int
    object_id: str
    kind: str
    platform: str
    complexity: str
    priority: str
    depends_on: list[str]
    blockers: list[str]
    effort_hours: int
    validation: str
    rationale: str

    def row(self) -> dict:
        d = self.__dict__.copy()
        d["depends_on"] = ", ".join(self.depends_on) or "—"
        d["blockers"] = "; ".join(self.blockers) or "—"
        return d


def _validation_requirements(kind: str, complexity: Complexity, est_gb: float) -> str:
    if kind == "TABLE":
        req = "Row & column counts, schema, nulls, distincts, aggregates, checksum, keyed sample diff"
        if est_gb >= 100:
            req += "; partition-level counts during cut-over"
        return req
    if kind == "VIEW":
        return "Result-set comparison (counts, aggregates, checksum) over a fixed period"
    if kind == "PROCEDURE":
        return "Functional regression suite with before/after snapshots"
    return "Output comparison on a pinned input sample" + ("; peer review of rewrite" if complexity != Complexity.LOW else "")


def build_plan(inv: SourceInventory, conversions: list[ConversionResult], assessment: AssessmentReport) -> list[PlanItem]:
    deps: dict[str, set[str]] = defaultdict(set)
    sizes = {t.fqn: t.est_prod_gb for t in inv.tables}
    for t in inv.tables:
        deps[t.fqn] |= set(t.depends_on)
    sql_by_id = {f"{c.platform.value}:{c.name}": c for c in conversions if c.object_type != "DDL"}
    for oid, c in sql_by_id.items():
        deps[oid] |= {r for r in (inv.resolve_reference(c.platform, ref) for ref in c.metrics.referenced_tables) if r}

    nodes = [o.object_id for o in assessment.objects]
    info = {o.object_id: o for o in assessment.objects}
    remaining = {n: {d for d in deps[n] if d in info} for n in nodes}
    waves: dict[str, int] = {}
    level = 1
    while remaining:
        ready = [n for n, d in remaining.items() if not d]
        if not ready:   # cycle: schedule the rest together and flag it
            ready = list(remaining)
            for n in ready:
                info[n].blockers.append("Dependency cycle")
        for n in ready:
            waves[n] = level
            remaining.pop(n)
        for d in remaining.values():
            d.difference_update(ready)
        level += 1

    def sort_key(n: str):
        o = info[n]
        return (waves[n], o.blocked, KIND_ORDER.get(o.object_kind, 2), COMPLEXITY_ORDER[o.complexity], n)

    items = []
    for seq, n in enumerate(sorted(nodes, key=sort_key), start=1):
        o = info[n]
        kind_group = "TABLE" if o.object_kind == "TABLE" else "SQL"
        hours = EFFORT_HOURS[(kind_group, o.complexity)] + (BLOCKER_HOURS if o.blocked else 0)
        upstream_blocked = [d for d in deps[n] if d in info and info[d].blocked]
        blockers = list(o.blockers) + [f"Upstream blocked: {d}" for d in upstream_blocked]
        if o.blocked:
            priority, why = "BLOCKED", "Needs redesign before it can be scheduled"
        elif waves[n] == 1 and o.complexity != Complexity.HIGH:
            priority, why = "P1", "Foundational object with no upstream dependencies; migrate first"
        elif o.complexity == Complexity.HIGH or blockers:
            priority, why = "P3", "High complexity or open issues; schedule after foundations are validated"
        else:
            priority, why = "P2", f"Depends on wave {waves[n] - 1} objects"
        items.append(PlanItem(seq, waves[n], n, o.object_kind, o.platform, o.complexity.value, priority,
                              sorted(d for d in deps[n] if d in info), blockers, hours,
                              _validation_requirements(o.object_kind, o.complexity, sizes.get(n, 0.0)), why))
    return items


def plan_df(items: list[PlanItem]) -> pd.DataFrame:
    return pd.DataFrame([i.row() for i in items])
