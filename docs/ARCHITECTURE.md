# System architecture

## Layers

```mermaid
flowchart TB
  subgraph Presentation
    UI[Streamlit app<br/>7 pages] --- NB[Databricks notebooks] --- CLI[CLI]
  end
  subgraph Orchestration
    PIPE[pipeline.run_pipeline]
  end
  subgraph Engines
    DISC[discovery] --> ASSESS[assessment]
    CONV[conversion<br/>SQLGlot + rule pack] --> ASSESS
    TYPE[typemap] --> CONV & ASSESS & VAL
    ASSESS --> PLAN[planner] --> MIG[migration<br/>+ normalize] --> VAL[validation]
    VAL --> MON[monitoring] --> REP[reporting]
  end
  subgraph Connectors
    SRC[SourceConnector<br/>Simulation · PostgreSQL · BigQuery · Snowflake]
    TGT[TargetConnector<br/>Local DuckDB · Spark/Unity Catalog · Databricks SQL]
  end
  Presentation --> PIPE --> Engines
  Engines --> Connectors
  MON --- CTRL[(control.duckdb<br/>status + events)]
```

## Key design decisions

| Decision | Rationale |
|---|---|
| Core library has no UI dependency | The same engine powers Streamlit, notebooks, CLI and tests |
| Two connector interfaces (`SourceConnector`, `TargetConnector`) sharing `Profilable` | Validation issues identical portable SQL to both sides; adding a platform means implementing one class |
| `TargetConnector.storage_type()` | Each target declares how a Databricks type is physically stored (DuckDB approximation, Spark landing types), so loads and schema checks stay consistent |
| Simulation first | Sample estates are DuckDB files with native-type catalogs, so every module is demonstrable with no credentials |
| Spark target for Databricks | Inside a notebook, data lands as managed Delta tables in Unity Catalog, which needs no token, warehouse or driver |
| Determinism everywhere | Seeded data, rule-based scoring, sorted plans, canonical hashing: identical runs give identical evidence |
| Lazy driver imports | Cloud drivers are optional; a missing driver produces a clear message, never a crash |

## Deployment options

```mermaid
flowchart LR
  subgraph Local
    L1[streamlit run] --> L2[(DuckDB sources)] --> L3[(DuckDB lakehouse)]
  end
  subgraph "Databricks Free Edition"
    D1[Notebook on serverless] --> D2[(DuckDB sources<br/>/tmp)] --> D3[(Unity Catalog<br/>Delta tables + volume)]
    D4[Databricks App<br/>app.yaml] --> D2
  end
  subgraph "Docker"
    K1[app container] --> K2[(PostgreSQL 16<br/>native types)]
  end
```

## Security

- Configuration comes only from environment variables; `.env` is git-ignored and `.env.example` holds no secrets.
- `Secret` values render as `Secret(********)` in any `repr`, `str` or f-string.
- Connector errors omit driver messages that might echo a connection string.
- The JSON log formatter redacts sensitive keys (`password`, `token`, `secret`, `api_key`, …), inline
  `key=value` secrets and bearer tokens. Unit tests cover each path.
- In the UI, passwords use masked inputs, live only in the browser session and are never persisted.
- On Databricks, the Spark target uses the notebook's own identity, so no tokens are handled at all.
