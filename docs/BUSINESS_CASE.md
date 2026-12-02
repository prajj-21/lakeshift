# Business case

## The problem

Enterprises moving from BigQuery, Snowflake or PostgreSQL to Databricks rarely fail on the data copy itself.
They fail on what surrounds it:

- **Unknown scope.** Nobody has a complete, current inventory of tables, types, dependencies and SQL.
- **Late surprises.** Stored procedures, hierarchical queries and semi-structured types surface mid-project,
  after the plan and budget are fixed.
- **Hand conversion.** Engineers translate SQL by hand, inconsistently, with no record of what was changed.
- **Unproven data.** Sign-off rests on row counts, which miss truncated decimals, case-folded keys and
  NULLs introduced in transit.
- **Opaque progress.** Status lives in spreadsheets, so steering committees see percentages they cannot trace.

## The solution

Lakeshift turns the migration into a repeatable, evidence-based pipeline:

| Stage | Outcome for the client |
|---|---|
| Discovery | Complete inventory in minutes instead of interview-driven spreadsheets |
| Assessment | A defensible readiness score whose every point is explained |
| Conversion | Bulk SQL translation with an audit trail of every fix and every open issue |
| Planning | Dependency-safe waves that start with low-risk, foundational objects |
| Validation | Eight deterministic checks per table, down to the changed record and column |
| Reporting | A board-ready PDF and data exports from the same source of truth |

## Value levers

The levers below are where accelerators of this kind create value. The figures are an **illustrative model
with stated assumptions**, not measured results. Replace them with the client's own numbers during scoping.

| Lever | Illustrative assumption | Effect |
|---|---|---|
| Faster assessment | Discovery and scoring automated for 80% of objects | Weeks of interviews become days of review |
| Conversion throughput | 50–70% of scripts convert without hand edits | Engineers focus on the blocked and manual tail |
| Fewer late surprises | Blockers identified before the plan is signed | Contingency is sized from evidence, not guesswork |
| Cheaper sign-off | Validation automated per table, per wave | Repeatable regression at every cut-over rehearsal |
| Lower exit risk | Run on Databricks Free Edition first | Proof of value before any paid commitment |

### Worked example (sample estate in this repository)

- **27 objects:** 12 tables and 15 SQL objects.
- **Conversion:** 4 objects convert cleanly and 5 need light review. 4 need a manual edit, and 5 are blocked (3 procedures, 1 CONNECT BY query, 1 BigQuery ML query).
- **Validation:** of 11 tables loaded, 4 had defects or differences. Each was detected and explained down to the column.
- **Effort:** the planner's heuristic sizes the work at 272 engineering hours. 180 of those (5 × 36 h) sit in the blocked items, which is where the conversation with the client should start.

## Why this approach is credible

- **Deterministic:** the same input always gives the same scores, conversions and verdicts. No model calls,
  no randomness.
- **Transparent:** scoring rules, conversion rules and validation tolerances are published and tested.
- **Honest:** converted SQL is never presented as guaranteed. Differences that may be acceptable are
  NEEDS REVIEW, not PASS.
- **Low barrier:** runs locally without credentials and natively on Databricks Free Edition.

## Engagement model

1. **Two-week assessment** using discovery, assessment and the planner. Deliverable: the executive report and a wave plan.
2. **Pilot wave** with P1 objects converted, loaded and validated on the client's Databricks workspace.
3. **Factory waves** repeating convert → load → validate per wave, with the monitoring dashboard as the steering view.
