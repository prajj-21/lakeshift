"""Reproducible sample source estates for BigQuery, Snowflake and PostgreSQL.

Each simulated source is a DuckDB file holding real rows (scaled down) plus a
catalog describing the *native* source types, keys and estimated production
sizes. Native types are deliberately varied so that assessment and conversion
have real incompatibilities to find (STRUCT, GEOGRAPHY, VARIANT, JSONB,
SERIAL, CITEXT, INTERVAL, arrays, ...).

Everything is driven by a single seed, so two runs produce identical data.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from ..models import Platform


@dataclass(frozen=True)
class Col:
    name: str
    native_type: str
    storage_type: str     # DuckDB type used in the local simulation store
    nullable: bool = True
    pk: bool = False


@dataclass(frozen=True)
class TableSpec:
    platform: Platform
    database: str
    schema: str
    name: str
    columns: tuple[Col, ...]
    rows: int
    est_prod_rows: int
    est_prod_gb: float
    fks: tuple[tuple[tuple[str, ...], str, tuple[str, ...]], ...] = ()

    @property
    def storage_schema(self) -> str:
        return self.schema.lower()

    @property
    def storage_table(self) -> str:
        return f"{self.storage_schema}.{self.name.lower()}"

    @property
    def fqn(self) -> str:
        return f"{self.database}.{self.schema}.{self.name}"


BQ, SF, PG = Platform.BIGQUERY, Platform.SNOWFLAKE, Platform.POSTGRES

CATALOG: tuple[TableSpec, ...] = (
    # ---------------- BigQuery: acme-analytics.retail ----------------
    TableSpec(BQ, "acme-analytics", "retail", "customers", (
        Col("customer_id", "INT64", "BIGINT", False, True),
        Col("email", "STRING", "VARCHAR"),
        Col("full_name", "STRING", "VARCHAR", False),
        Col("country", "STRING", "VARCHAR"),
        Col("signup_ts", "TIMESTAMP", "TIMESTAMP", False),
        Col("loyalty", "STRUCT<tier STRING, points INT64>", "VARCHAR"),
        Col("tags", "ARRAY<STRING>", "VARCHAR"),
    ), 2000, 48_000_000, 22.5),
    TableSpec(BQ, "acme-analytics", "retail", "products", (
        Col("product_id", "INT64", "BIGINT", False, True),
        Col("sku", "STRING", "VARCHAR", False),
        Col("category", "STRING", "VARCHAR"),
        Col("unit_price", "NUMERIC(10,2)", "DECIMAL(10,2)", False),
        Col("attributes", "JSON", "VARCHAR"),
    ), 300, 85_000, 0.1),
    TableSpec(BQ, "acme-analytics", "retail", "orders", (
        Col("order_id", "INT64", "BIGINT", False, True),
        Col("customer_id", "INT64", "BIGINT", False),
        Col("order_ts", "TIMESTAMP", "TIMESTAMP", False),
        Col("status", "STRING", "VARCHAR", False),
        Col("total_amount", "NUMERIC(12,2)", "DECIMAL(12,2)", False),
        Col("store_location", "GEOGRAPHY", "VARCHAR"),
    ), 8000, 480_000_000, 210.0,
        fks=((("customer_id",), "acme-analytics.retail.customers", ("customer_id",)),)),
    TableSpec(BQ, "acme-analytics", "retail", "order_items", (
        Col("order_item_id", "INT64", "BIGINT", False, True),
        Col("order_id", "INT64", "BIGINT", False),
        Col("product_id", "INT64", "BIGINT", False),
        Col("quantity", "INT64", "BIGINT", False),
        Col("unit_price", "NUMERIC(10,2)", "DECIMAL(10,2)", False),
    ), 20000, 1_350_000_000, 640.0,
        fks=((("order_id",), "acme-analytics.retail.orders", ("order_id",)),
             (("product_id",), "acme-analytics.retail.products", ("product_id",)))),
    # ---------------- Snowflake: FINANCE_DW.CORE ----------------
    TableSpec(SF, "FINANCE_DW", "CORE", "GL_ACCOUNTS", (
        Col("ACCOUNT_ID", "NUMBER(38,0)", "BIGINT", False, True),
        Col("ACCOUNT_NAME", "VARCHAR(200)", "VARCHAR", False),
        Col("ACCOUNT_TYPE", "VARCHAR(30)", "VARCHAR", False),
        Col("PARENT_ACCOUNT_ID", "NUMBER(38,0)", "BIGINT"),
    ), 120, 4_200, 0.01,
        fks=((("PARENT_ACCOUNT_ID",), "FINANCE_DW.CORE.GL_ACCOUNTS", ("ACCOUNT_ID",)),)),
    TableSpec(SF, "FINANCE_DW", "CORE", "GL_TRANSACTIONS", (
        Col("TXN_ID", "NUMBER(38,0)", "BIGINT", False, True),
        Col("ACCOUNT_ID", "NUMBER(38,0)", "BIGINT", False),
        Col("TXN_DATE", "DATE", "DATE", False),
        Col("AMOUNT", "NUMBER(18,2)", "DECIMAL(18,2)", False),
        Col("CURRENCY", "VARCHAR(3)", "VARCHAR", False),
        Col("METADATA", "VARIANT", "VARCHAR"),
    ), 25000, 920_000_000, 180.0,
        fks=((("ACCOUNT_ID",), "FINANCE_DW.CORE.GL_ACCOUNTS", ("ACCOUNT_ID",)),)),
    TableSpec(SF, "FINANCE_DW", "CORE", "FX_RATES", (
        Col("RATE_DATE", "DATE", "DATE", False, True),
        Col("CURRENCY", "VARCHAR(3)", "VARCHAR", False, True),
        Col("RATE_TO_USD", "FLOAT", "DOUBLE", False),
    ), 1500, 95_000, 0.02),
    TableSpec(SF, "FINANCE_DW", "CORE", "BUDGETS", (
        Col("BUDGET_ID", "NUMBER(38,0)", "BIGINT", False, True),
        Col("ACCOUNT_ID", "NUMBER(38,0)", "BIGINT", False),
        Col("FISCAL_YEAR", "NUMBER(4,0)", "INTEGER", False),
        Col("AMOUNT", "NUMBER(18,2)", "DECIMAL(18,2)", False),
    ), 360, 12_000, 0.01,
        fks=((("ACCOUNT_ID",), "FINANCE_DW.CORE.GL_ACCOUNTS", ("ACCOUNT_ID",)),)),
    # ---------------- PostgreSQL: crm.public ----------------
    TableSpec(PG, "crm", "public", "accounts", (
        Col("account_id", "SERIAL", "INTEGER", False, True),
        Col("name", "TEXT", "VARCHAR", False),
        Col("industry", "TEXT", "VARCHAR"),
        Col("created_at", "TIMESTAMPTZ", "TIMESTAMP", False),
        Col("settings", "JSONB", "VARCHAR"),
    ), 500, 140_000, 0.3),
    TableSpec(PG, "crm", "public", "contacts", (
        Col("contact_id", "SERIAL", "INTEGER", False, True),
        Col("account_id", "INTEGER", "INTEGER", False),
        Col("email", "CITEXT", "VARCHAR", False),
        Col("phone", "TEXT", "VARCHAR"),
        Col("is_active", "BOOLEAN", "BOOLEAN", False),
    ), 2500, 1_900_000, 1.1,
        fks=((("account_id",), "crm.public.accounts", ("account_id",)),)),
    TableSpec(PG, "crm", "public", "opportunities", (
        Col("opp_id", "BIGSERIAL", "BIGINT", False, True),
        Col("account_id", "INTEGER", "INTEGER", False),
        Col("stage", "opp_stage", "VARCHAR", False),   # user-defined ENUM
        Col("amount", "NUMERIC(12,2)", "DECIMAL(12,2)"),
        Col("close_date", "DATE", "DATE"),
        Col("tags", "TEXT[]", "VARCHAR"),
    ), 3000, 2_600_000, 1.8,
        fks=((("account_id",), "crm.public.accounts", ("account_id",)),)),
    TableSpec(PG, "crm", "public", "activities", (
        Col("activity_id", "BIGINT", "BIGINT", False, True),
        Col("contact_id", "INTEGER", "INTEGER", False),
        Col("activity_type", "TEXT", "VARCHAR", False),
        Col("occurred_at", "TIMESTAMPTZ", "TIMESTAMP", False),
        Col("duration", "INTERVAL", "VARCHAR"),
    ), 12000, 38_000_000, 9.4,
        fks=((("contact_id",), "crm.public.contacts", ("contact_id",)),)),
)

SOURCE_DATABASE_LABEL = {
    BQ: "acme-analytics (project)",
    SF: "FINANCE_DW",
    PG: "crm",
}

FIRST = ["Ava", "Liam", "Noah", "Mia", "Arjun", "Priya", "Chen", "Sofia", "Omar", "Lena", "Kofi", "Yuki"]
LAST = ["Patel", "Garcia", "Nguyen", "Smith", "Kumar", "Rossi", "Okafor", "Müller", "Tanaka", "Silva"]
COUNTRIES = ["US", "IN", "GB", "DE", "JP", "BR", "AU", None]


def _ts(rng: np.random.Generator, n: int, start: datetime, days: int) -> list[datetime]:
    secs = rng.integers(0, days * 86400, n)
    return [start + timedelta(seconds=int(s)) for s in secs]


def _with_nulls(rng, values: list, rate: float) -> list:
    mask = rng.random(len(values)) < rate
    return [None if m else v for v, m in zip(values, mask)]


def _generate_frames(seed: int) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    f: dict[str, pd.DataFrame] = {}

    # --- BigQuery retail ---
    n = 2000
    ids = np.arange(1, n + 1)
    f["retail.customers"] = pd.DataFrame({
        "customer_id": ids,
        "email": _with_nulls(rng, [f"customer{i}@example.com" for i in ids], 0.03),
        "full_name": [f"{FIRST[i % len(FIRST)]} {LAST[(i * 7) % len(LAST)]}" for i in ids],
        "country": [COUNTRIES[k] for k in rng.integers(0, len(COUNTRIES), n)],
        "signup_ts": _ts(rng, n, datetime(2019, 1, 1), 1800),
        "loyalty": [json.dumps({"tier": ["bronze", "silver", "gold"][k], "points": int(p)})
                    for k, p in zip(rng.integers(0, 3, n), rng.integers(0, 50000, n))],
        "tags": _with_nulls(rng, [json.dumps(list(rng.choice(["vip", "promo", "b2b", "churn-risk"], 2, replace=False)))
                                  for _ in range(n)], 0.2),
    })
    n = 300
    cats = ["apparel", "home", "electronics", "grocery", "beauty"]
    f["retail.products"] = pd.DataFrame({
        "product_id": np.arange(1, n + 1),
        "sku": [f"SKU-{100000 + i}" for i in range(n)],
        "category": [cats[k] for k in rng.integers(0, len(cats), n)],
        "unit_price": np.round(rng.uniform(2, 400, n), 2),
        "attributes": [json.dumps({"color": c, "weight_g": int(w)})
                       for c, w in zip(rng.choice(["red", "blue", "black", "white"], n), rng.integers(50, 5000, n))],
    })
    n = 8000
    f["retail.orders"] = pd.DataFrame({
        "order_id": np.arange(1, n + 1),
        "customer_id": rng.integers(1, 2001, n),
        "order_ts": _ts(rng, n, datetime(2023, 1, 1), 700),
        "status": rng.choice(["COMPLETE", "SHIPPED", "CANCELLED", "RETURNED"], n, p=[.7, .15, .1, .05]),
        "total_amount": np.round(rng.uniform(5, 1500, n), 2),
        "store_location": _with_nulls(rng, [f"POINT({lon:.4f} {lat:.4f})" for lon, lat in
                                            zip(rng.uniform(-122, -71, n), rng.uniform(25, 48, n))], 0.4),
    })
    n = 20000
    f["retail.order_items"] = pd.DataFrame({
        "order_item_id": np.arange(1, n + 1),
        "order_id": rng.integers(1, 8001, n),
        "product_id": rng.integers(1, 301, n),
        "quantity": rng.integers(1, 6, n),
        "unit_price": np.round(rng.uniform(2, 400, n), 2),
    })

    # --- Snowflake FINANCE_DW.CORE ---
    n = 120
    parents = [None if i <= 10 else int(rng.integers(1, min(i, 40))) for i in range(1, n + 1)]
    f["core.gl_accounts"] = pd.DataFrame({
        "ACCOUNT_ID": np.arange(1, n + 1),
        "ACCOUNT_NAME": [f"GL {1000 + i * 10} {['Cash', 'Receivables', 'Revenue', 'COGS', 'Opex'][i % 5]}" for i in range(n)],
        "ACCOUNT_TYPE": [["ASSET", "ASSET", "REVENUE", "EXPENSE", "EXPENSE"][i % 5] for i in range(n)],
        "PARENT_ACCOUNT_ID": parents,
    })
    n = 25000
    f["core.gl_transactions"] = pd.DataFrame({
        "TXN_ID": np.arange(1, n + 1),
        "ACCOUNT_ID": rng.integers(1, 121, n),
        "TXN_DATE": [date(2024, 1, 1) + timedelta(days=int(d)) for d in rng.integers(0, 300, n)],
        "AMOUNT": np.round(rng.normal(0, 2500, n), 2),
        "CURRENCY": rng.choice(["USD", "EUR", "GBP", "INR", "JPY"], n, p=[.5, .2, .1, .15, .05]),
        "METADATA": _with_nulls(rng, [json.dumps({"source": s, "batch": int(b)}) for s, b in
                                      zip(rng.choice(["sap", "netsuite", "manual"], n), rng.integers(1, 400, n))], 0.05),
    })
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(300)]
    base = {"USD": 1.0, "EUR": 1.09, "GBP": 1.27, "INR": 0.012, "JPY": 0.0068}
    rows = [(d, c, round(base[c] * (1 + rng.normal(0, 0.01)), 6)) for d in days for c in base]
    f["core.fx_rates"] = pd.DataFrame(rows, columns=["RATE_DATE", "CURRENCY", "RATE_TO_USD"])
    n = 360
    f["core.budgets"] = pd.DataFrame({
        "BUDGET_ID": np.arange(1, n + 1),
        "ACCOUNT_ID": [(i % 120) + 1 for i in range(n)],
        "FISCAL_YEAR": [2023 + i // 120 for i in range(n)],
        "AMOUNT": np.round(rng.uniform(10_000, 900_000, n), 2),
    })

    # --- PostgreSQL crm.public ---
    n = 500
    f["public.accounts"] = pd.DataFrame({
        "account_id": np.arange(1, n + 1),
        "name": [f"{LAST[i % len(LAST)]} {['Holdings', 'Labs', 'Retail', 'Logistics'][i % 4]} {i}" for i in range(n)],
        "industry": _with_nulls(rng, list(rng.choice(["tech", "finance", "health", "retail", "energy"], n)), 0.08),
        "created_at": _ts(rng, n, datetime(2018, 1, 1), 2000),
        "settings": [json.dumps({"tier": t, "region": r}) for t, r in
                     zip(rng.choice(["free", "pro", "enterprise"], n), rng.choice(["amer", "emea", "apac"], n))],
    })
    n = 2500
    f["public.contacts"] = pd.DataFrame({
        "contact_id": np.arange(1, n + 1),
        "account_id": rng.integers(1, 501, n),
        "email": [f"Contact.{i}@Client{i % 97}.com" for i in range(1, n + 1)],
        "phone": _with_nulls(rng, [f"+1-555-{int(x):04d}" for x in rng.integers(0, 9999, n)], 0.1),
        "is_active": rng.random(n) > 0.15,
    })
    n = 3000
    f["public.opportunities"] = pd.DataFrame({
        "opp_id": np.arange(1, n + 1),
        "account_id": rng.integers(1, 501, n),
        "stage": rng.choice(["prospect", "qualified", "proposal", "won", "lost"], n),
        "amount": _with_nulls(rng, list(np.round(rng.uniform(1_000, 250_000, n), 2)), 0.05),
        "close_date": _with_nulls(rng, [date(2024, 1, 1) + timedelta(days=int(d)) for d in rng.integers(0, 540, n)], 0.1),
        "tags": [json.dumps(list(rng.choice(["inbound", "partner", "renewal", "upsell"], 1))) for _ in range(n)],
    })
    n = 12000
    f["public.activities"] = pd.DataFrame({
        "activity_id": np.arange(1, n + 1),
        "contact_id": rng.integers(1, 2501, n),
        "activity_type": rng.choice(["call", "email", "meeting", "demo"], n),
        "occurred_at": _ts(rng, n, datetime(2024, 1, 1), 500),
        "duration": [f"00:{int(m):02d}:00" for m in rng.integers(5, 60, n)],
    })
    return f


def spec_by_storage(name: str) -> TableSpec:
    for spec in CATALOG:
        if spec.storage_table == name:
            return spec
    raise KeyError(name)


def source_db_path(data_dir: Path, platform: Platform) -> Path:
    return data_dir / f"source_{platform.value}.duckdb"


def build_sample_sources(data_dir: Path, seed: int = 42, force: bool = False) -> dict[Platform, Path]:
    """Create one DuckDB file per simulated source platform. Idempotent."""
    data_dir.mkdir(parents=True, exist_ok=True)
    paths = {p: source_db_path(data_dir, p) for p in Platform}
    if not force and all(p.exists() for p in paths.values()):
        return paths
    frames = _generate_frames(seed)
    for platform, path in paths.items():
        if path.exists():
            path.unlink()
        con = duckdb.connect(str(path))
        try:
            for spec in (s for s in CATALOG if s.platform == platform):
                con.execute(f"CREATE SCHEMA IF NOT EXISTS {spec.storage_schema}")
                cols = ", ".join(f'"{c.name}" {c.storage_type}' for c in spec.columns)
                con.execute(f"CREATE TABLE {spec.storage_table} ({cols})")
                df = frames[spec.storage_table]
                con.register("df_src", df)
                col_list = ", ".join(f'"{c.name}"' for c in spec.columns)
                con.execute(f"INSERT INTO {spec.storage_table} SELECT {col_list} FROM df_src")
                con.unregister("df_src")
        finally:
            con.close()
    return paths
