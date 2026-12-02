# Migration lifecycle

```mermaid
stateDiagram-v2
  [*] --> DISCOVERED: inventory + profiling
  DISCOVERED --> ASSESSED: complexity points + band
  ASSESSED --> CONVERTED: DDL generated / SQL converted
  ASSESSED --> FAILED: blocked SQL (needs redesign)
  CONVERTED --> MIGRATED: data loaded to target
  MIGRATED --> VALIDATED: all checks PASS
  MIGRATED --> MIGRATED: NEEDS REVIEW (awaiting decision)
  MIGRATED --> FAILED: any check FAIL
  FAILED --> CONVERTED: fixed and re-run
  VALIDATED --> [*]
```

| Stage | Entry criteria | Exit evidence | Lakeshift artefact |
|---|---|---|---|
| Discover | Source reachable (or simulation) | Tables, columns, native types, keys, nulls, distincts, dependencies | `source_inventory.csv`, `column_inventory.csv`, `dependencies.csv` |
| Assess | Inventory complete | Points, band and reasons per object; readiness score | `complexity_assessment.csv`, `readiness_by_platform.csv` |
| Convert | Object assessed | Databricks DDL/SQL, findings, confidence | `conversion_results.csv`, `conversion_findings.csv` |
| Plan | Conversions known | Waves, priorities, blockers, effort, validation needs | `migration_plan.csv` |
| Migrate | Upstream wave loaded; not blocked | Rows landed in target | Load log in the Validation Center |
| Validate | Table loaded | Eight checks with PASS / FAIL / NEEDS REVIEW and reasons | `validation_summary.csv`, `validation_checks.csv` |
| Monitor | Any stage | Status per object, event log, completion % | `migration_status.csv` |
| Report | Any time | Executive PDF, risks, next steps | `executive_report.pdf`, `risk_register.csv`, `recommendations.csv` |

## Completion metrics

Two numbers are always shown together so neither can flatter progress:

- **Lifecycle-weighted completion:** stage weights are assessed 0.2, converted 0.4, migrated 0.7, validated 1.0, failed 0.
- **Strict completion:** validated objects ÷ all objects.

## Priorities

| Priority | Rule |
|---|---|
| P1 | Wave 1 (no dependencies) and not HIGH complexity. Migrate first |
| P2 | Not blocked; depends on earlier waves |
| P3 | HIGH complexity or open issues. Schedule after foundations validate |
| BLOCKED | Contains a blocker finding. Redesign before scheduling |
