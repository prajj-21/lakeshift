"""Create the sample CRM schema in a real PostgreSQL database with native types
(SERIAL, CITEXT, ENUM, JSONB, TIMESTAMPTZ, INTERVAL, TEXT[], foreign keys) and
load the same seeded rows used in simulation mode.

    export LS_PG_HOST=localhost LS_PG_DATABASE=crm LS_PG_USER=lakeshift LS_PG_PASSWORD=...
    python scripts/seed_postgres.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from accelerator.config import load_settings  # noqa: E402
from accelerator.connectors.simulation import SimulationSourceConnector  # noqa: E402
from accelerator.models import Platform  # noqa: E402

DDL = """
CREATE EXTENSION IF NOT EXISTS citext;
DROP TABLE IF EXISTS {s}.activities, {s}.opportunities, {s}.contacts, {s}.accounts CASCADE;
DROP TYPE IF EXISTS {s}.opp_stage;
CREATE TYPE {s}.opp_stage AS ENUM ('prospect', 'qualified', 'proposal', 'won', 'lost');
CREATE TABLE {s}.accounts (
  account_id SERIAL PRIMARY KEY, name TEXT NOT NULL, industry TEXT,
  created_at TIMESTAMPTZ NOT NULL, settings JSONB);
CREATE TABLE {s}.contacts (
  contact_id SERIAL PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES {s}.accounts (account_id),
  email CITEXT NOT NULL, phone TEXT, is_active BOOLEAN NOT NULL);
CREATE TABLE {s}.opportunities (
  opp_id BIGSERIAL PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES {s}.accounts (account_id),
  stage {s}.opp_stage NOT NULL, amount NUMERIC(12,2), close_date DATE, tags TEXT[]);
CREATE TABLE {s}.activities (
  activity_id BIGINT PRIMARY KEY, contact_id INTEGER NOT NULL REFERENCES {s}.contacts (contact_id),
  activity_type TEXT NOT NULL, occurred_at TIMESTAMPTZ NOT NULL, duration INTERVAL);
"""


def _clean(v):
    try:
        import pandas as pd
        if v is None or pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v.item() if hasattr(v, "item") else v


def main() -> int:
    import psycopg

    settings = load_settings()
    pg = settings.postgres
    if not pg.configured:
        print("Set LS_PG_HOST, LS_PG_DATABASE, LS_PG_USER and LS_PG_PASSWORD first.")
        return 1
    source = SimulationSourceConnector(Platform.POSTGRES, settings.data_dir, settings.random_seed)
    tables = {t.name: t for t in source.discover_tables()}
    s = pg.schema
    with psycopg.connect(host=pg.host, port=pg.port, dbname=pg.database, user=pg.user,
                         password=pg.password.reveal()) as con:
        con.execute(DDL.format(s=s))
        for name in ("accounts", "contacts", "opportunities", "activities"):
            t = tables[name]
            cols = [c.name for c in t.columns]
            df = source.fetch_rows(t, cols, t.primary_key, None)
            if name == "opportunities":
                df["tags"] = df["tags"].map(lambda x: json.loads(x) if isinstance(x, str) else x)
            rows = [tuple(_clean(v) for v in r) for r in df.astype(object).itertuples(index=False, name=None)]
            placeholders = ", ".join(["%s"] * len(cols))
            with con.cursor() as cur:
                cur.executemany(f"INSERT INTO {s}.{name} ({', '.join(cols)}) VALUES ({placeholders})", rows)
            print(f"loaded {len(rows):>6} rows into {s}.{name}")
        for name, key in (("accounts", "account_id"), ("contacts", "contact_id"), ("opportunities", "opp_id")):
            con.execute(f"SELECT setval(pg_get_serial_sequence('{s}.{name}', '{key}'), (SELECT max({key}) FROM {s}.{name}))")
        con.execute("ANALYZE")
    print("Done. Run the app with 'Use live source connections', or: pytest tests/integration/test_postgres_live.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
