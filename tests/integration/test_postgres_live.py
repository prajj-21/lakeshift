"""Live PostgreSQL discovery. Runs only when LS_PG_HOST is set
(e.g. `docker compose up -d postgres && python scripts/seed_postgres.py`)."""
import os

import pytest

pytestmark = pytest.mark.skipif(not os.getenv("LS_PG_HOST"), reason="LS_PG_HOST not set")


def test_live_postgres_discovery():
    pytest.importorskip("psycopg")
    from accelerator.config import load_settings
    from accelerator.connectors.live import PostgresConnector
    conn = PostgresConnector(load_settings().postgres)
    assert conn.test_connection().ok
    tables = {t.name: t for t in conn.discover_tables()}
    assert {"accounts", "contacts", "opportunities", "activities"} <= set(tables)
    assert tables["accounts"].primary_key == ["account_id"]
    assert any(c.native_type == "SERIAL" for c in tables["accounts"].columns)
