# Lakeshift: Cloud-to-Lakehouse Migration Accelerator

Assess, convert, migrate and validate **Google BigQuery**, **Snowflake** and **PostgreSQL** estates into the
**Databricks Lakehouse**, from one application.

Lakeshift discovers the source estate, scores migration complexity with transparent rules, converts SQL to
Databricks SQL, sequences the work into dependency waves, loads data into Delta tables and proves the result
with deterministic source-to-target validation. It ends with stakeholder-ready CSV and PDF reports.

It runs **fully locally with no cloud credentials** (seeded sample estates in DuckDB), and runs **natively on
Databricks Free Edition**, where it writes real Delta tables into Unity Catalog and validates them.

## Demo

[![Lakeshift walkthrough. Click to watch the full video](docs/demo/lakeshift_demo_preview.gif)](docs/demo/lakeshift_demo.mp4)

*The preview plays at 2× speed. Click it to open the full one-minute walkthrough ([MP4](docs/demo/lakeshift_demo.mp4)).*

<table>
  <tr>
    <td><img src="docs/screenshots/app_dashboard.png" alt="Executive dashboard"><br><sub>Executive dashboard</sub></td>
    <td><img src="docs/screenshots/app_assessment.png" alt="Migration assessment"><br><sub>Migration assessment</sub></td>
    <td><img src="docs/screenshots/app_converter.png" alt="SQL converter"><br><sub>SQL converter</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/app_planner.png" alt="Migration planner"><br><sub>Migration planner</sub></td>
    <td><img src="docs/screenshots/app_validation.png" alt="Validation center"><br><sub>Validation center</sub></td>
    <td><img src="docs/screenshots/app_reports.png" alt="Reports and recommendations"><br><sub>Reports and recommendations</sub></td>
  </tr>
</table>

## What it does

| Module | What you get |
|---|---|
| 1 · Source connection | Simulation by default; live PostgreSQL, BigQuery (free sandbox) and Snowflake connectors. Secrets are masked, never logged |
| 2 · Source discovery | One inventory of databases, schemas, tables, columns, native types, row counts, primary keys, null and distinct statistics, and dependencies |
| 3 · Migration assessment | LOW / MEDIUM / HIGH complexity per object and a 0–100 readiness score, every point traceable to a published rule |
| 4 · SQL conversion | SQLGlot transpilation plus a 26-rule deterministic pack that auto-fixes what it safely can and flags the rest, with confidence scores |
| 5 · Migration planner | Dependency waves, priorities (P1/P2/P3/BLOCKED), blockers, heuristic effort and validation requirements per object |
| 6 · Data validation | Row and column counts, schema compatibility, nulls, distincts, aggregate totals, order-independent SHA-256 checksum and a keyed record diff, giving PASS / FAIL / NEEDS REVIEW with reasons |
| 7 · Migration monitoring | Lifecycle status per object (discovered → validated), completion % and an event log |
| 8 · Executive reporting | PDF executive report and 14 CSV exports: inventory, risks, conversion, validation, next steps |

### Why SQLGlot alone is not enough

SQLGlot translates syntax well, but on its own it silently passes through constructs that fail on Databricks.
Lakeshift's rule pack catches them:

| Construct | Plain SQLGlot output | Lakeshift |
|---|---|---|
| `CONNECT BY PRIOR` (Snowflake) | Passed through unchanged | **Blocked**, with a recursive CTE rewrite path |
| `SERIAL`, `JSONB`, `CITEXT` (PostgreSQL) | Passed through unchanged | Auto-mapped to `BIGINT` identity / `STRING`, reported |
| `PARTITION BY DATE(ts)` (BigQuery) | `PARTITIONED BY ()` (invalid) | Removed, with a liquid clustering recommendation |
| `LATERAL FLATTEN` (Snowflake) | Invalid `EXPLODE(input => …)` | Flagged for a manual rewrite |
| `UNIQUE` constraint | Silently dropped | Reported, with a validation follow-up |
| `@>` JSONB containment | Passed through unchanged | Flagged for a manual rewrite |

Converted SQL is **never** described as guaranteed to execute. Confidence means *no known incompatibility
was detected*.

## Quick start

### Option A: Databricks Free Edition (recommended)

1. Push this repository to GitHub (see [docs/DATABRICKS_GUIDE.md](docs/DATABRICKS_GUIDE.md)).
2. In Databricks: **Workspace → Create → Git folder**, then paste the repository URL.
3. Open `notebooks/01_lakeshift_demo` and click **Run all** on serverless compute.

Eleven tables land as Delta tables in `workspace.lakeshift_*`. The results go to `workspace.lakeshift_control`,
and the PDF and CSVs go to the `workspace.lakeshift_control.reports` volume. Full walkthrough, including the
screenshot checklist and how to deploy the UI as a Databricks App: [docs/DATABRICKS_GUIDE.md](docs/DATABRICKS_GUIDE.md).

### Option B: local

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app/streamlit_app.py                      # http://localhost:8501
```

Command line:

```bash
python -m accelerator.cli run                                  # full pipeline → ./reports (CSV + PDF)
python -m accelerator.cli convert my_query.sql --dialect snowflake
```

### Option C: Docker with a live PostgreSQL source

```bash
cp .env.example .env                     # set LS_PG_PASSWORD
docker compose up -d postgres
pip install -r requirements.txt "psycopg[binary]"
python scripts/seed_postgres.py          # CRM schema with SERIAL, CITEXT, ENUM, JSONB, INTERVAL, TEXT[]
docker compose --profile app up --build  # UI on :8501; switch on "Use live source connections"
```

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    BQ[BigQuery] & SF[Snowflake] & PG[PostgreSQL] & SIM[Sample estates<br/>DuckDB]
  end
  Sources --> C[Connectors] --> D[Discovery<br/>inventory + profiling]
  D --> A[Assessment<br/>rules + readiness]
  SQL[SQL scripts] --> V[Conversion<br/>SQLGlot + rule pack] --> A
  A --> P[Planner<br/>dependency waves]
  P --> M[Migration<br/>landing normalisation]
  M --> T[(Targets<br/>Unity Catalog Delta · Databricks SQL · local DuckDB)]
  T --> VAL[Validation<br/>8 deterministic checks]
  VAL --> MON[Monitoring<br/>control DB + events]
  MON --> R[Reports<br/>PDF + CSV · Streamlit UI · Delta results]
```

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/TECHNICAL_DESIGN.md](docs/TECHNICAL_DESIGN.md)

## Repository layout

```
accelerator/              core library (no UI dependencies)
  connectors/             base interfaces · simulation · live (PG/BQ/SF) · Databricks SQL · Spark (UC Delta)
  sample_data/            seeded generator for the three sample estates
  config.py               environment-only configuration; Secret type that never renders
  logging_utils.py        JSON structured logs with secret redaction
  discovery.py  assessment.py  conversion.py  typemap.py  planner.py
  migration.py  normalize.py  validation.py  monitoring.py  reporting.py  pipeline.py  cli.py
app/                      Streamlit UI (7 pages)
notebooks/                Databricks notebooks (end-to-end demo, results SQL)
sample_sql/               18 BigQuery/Snowflake/PostgreSQL scripts with deliberate incompatibilities
tests/                    unit + integration (local, Spark/ANSI target, live PostgreSQL)
scripts/                  seed_postgres.py · generate_docs.py
docs/                     business case, architecture, lifecycle, design, matrix, methodology, reports, deck
app.yaml                  Databricks Apps manifest
```

## Configuration

Everything is configured through environment variables; see [`.env.example`](.env.example). Nothing is
required for simulation mode. Secrets are wrapped in a `Secret` type, excluded from `describe()` output and
connector errors, and redacted from structured logs by key name and by inline pattern.

## Testing

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

The suite has 57 tests:

- **Unit tests** cover type mapping, conversion rules, scoring, planning, canonicalisation and secret redaction.
- **Integration tests** cover the full pipeline in two modes. With demo defects on, every injected defect is caught and nothing else fails. With clean data, every table passes. The suite also checks determinism, reports and the CLI.
- **A Spark target test** runs with ANSI mode, as on Databricks serverless. It skips if Java is unavailable.
- **A live PostgreSQL test** runs when `LS_PG_HOST` is set.

CI runs all of it, including PostgreSQL and Spark: [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

## Honest limits

- Simulation sizes are scaled down. Production-size estimates drive sizing risk, not the row counts profiled.
- Effort hours are planning heuristics, not commitments.
- The BigQuery and Snowflake live connectors follow each vendor's documented `INFORMATION_SCHEMA`. They are exercised against real services only when you configure credentials.
- Demo defect scenarios apply only in simulation mode. Turn them off with `LS_INJECT_DEMO_DEFECTS=false` or the sidebar toggle.

## Documentation

[Business case](docs/BUSINESS_CASE.md) · [Executive summary](docs/EXECUTIVE_SUMMARY.md) ·
[Architecture](docs/ARCHITECTURE.md) · [Migration lifecycle](docs/MIGRATION_LIFECYCLE.md) ·
[Technical design](docs/TECHNICAL_DESIGN.md) · [SQL compatibility matrix](docs/SQL_COMPATIBILITY_MATRIX.md) ·
[Data validation methodology](docs/DATA_VALIDATION_METHODOLOGY.md) ·
[Sample assessment report](docs/SAMPLE_ASSESSMENT_REPORT.md) · [Databricks guide](docs/DATABRICKS_GUIDE.md) ·
[Consulting presentation](docs/Lakeshift_Consulting_Presentation.pptx)

## License

MIT. See [LICENSE](LICENSE).
