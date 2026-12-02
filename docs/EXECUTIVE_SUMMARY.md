# Executive summary

**Lakeshift** is a migration accelerator that moves BigQuery, Snowflake and PostgreSQL estates into the
Databricks Lakehouse with evidence at every step.

**What it does.** It inventories the source estate and scores each object's migration complexity with
published rules. It converts SQL to Databricks SQL and flags what needs human attention. It orders the
work into dependency-safe waves, loads data into Delta tables, and proves every table with eight
deterministic validation checks.

**What we found on the sample estate** (27 objects across three platforms):

- Readiness is **59/100, "ready with remediation"**. Snowflake is the most ready (66) and BigQuery the least (52).
- **5 objects are blocked** and need redesign: three stored procedures, one hierarchical query and one BigQuery ML call. These carry two-thirds of the estimated effort and should be scoped first.
- **4 of 18 SQL scripts** converted with no issues found and a further 5 need only a semantic review.
- **7 of 11 loaded tables** passed every check. Validation caught all four planted defects:
  - 36 missing rows
  - 15 case-changed emails
  - 100 lost interval values
  - a currency amount stored with floating-point precision

**Recommended next steps**

1. Redesign the five blocked objects (owners assigned, two-week spikes).
2. Fix and reload the three failed tables, then re-validate.
3. Agree an acceptance rule for the decimal-to-double difference.
4. Start wave 1 with the five foundational, low-risk tables.
5. Register migrated tables in Unity Catalog with owners and tags.

**How to see it.** Run `notebooks/01_lakeshift_demo` on Databricks Free Edition, or
`streamlit run app/streamlit_app.py` locally. The full report is in
[SAMPLE_ASSESSMENT_REPORT.md](SAMPLE_ASSESSMENT_REPORT.md) and [sample/executive_report.pdf](sample/executive_report.pdf).
