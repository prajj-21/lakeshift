"""Migration monitoring: a small control database tracking each object's
lifecycle status plus an append-only event log.

Completion % is lifecycle-weighted: DISCOVERED 0, ASSESSED 0.2, CONVERTED 0.4,
MIGRATED 0.7, VALIDATED 1.0, FAILED 0. The strict measure (validated / total)
is reported alongside it, so neither number can flatter the other.
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

from .models import ObjectStatus

STAGE_WEIGHT = {ObjectStatus.DISCOVERED: 0.0, ObjectStatus.ASSESSED: 0.2, ObjectStatus.CONVERTED: 0.4,
                ObjectStatus.MIGRATED: 0.7, ObjectStatus.VALIDATED: 1.0, ObjectStatus.FAILED: 0.0}
ORDER = [ObjectStatus.DISCOVERED, ObjectStatus.ASSESSED, ObjectStatus.CONVERTED,
         ObjectStatus.MIGRATED, ObjectStatus.VALIDATED]


class StateStore:
    def __init__(self, path: Path, reset: bool = False):
        self.path = path
        if reset and path.exists():
            path.unlink()
        self._lock = threading.Lock()
        self._exec("""CREATE TABLE IF NOT EXISTS object_status (
            object_id VARCHAR PRIMARY KEY, kind VARCHAR, platform VARCHAR, status VARCHAR,
            detail VARCHAR, updated_at TIMESTAMP)""")
        self._exec("""CREATE TABLE IF NOT EXISTS events (
            ts TIMESTAMP, object_id VARCHAR, status VARCHAR, detail VARCHAR)""")

    def _exec(self, sql: str, params=None, fetch: bool = False):
        with self._lock:
            con = duckdb.connect(str(self.path))
            try:
                cur = con.execute(sql, params or [])
                return cur.fetchdf() if fetch else None
            finally:
                con.close()

    def set_status(self, object_id: str, kind: str, platform: str, status: ObjectStatus, detail: str = "") -> None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        self._exec("""INSERT INTO object_status VALUES (?, ?, ?, ?, ?, ?)
                      ON CONFLICT (object_id) DO UPDATE SET status = excluded.status,
                      detail = excluded.detail, updated_at = excluded.updated_at""",
                   [object_id, kind, platform, status.value, detail, now])
        self._exec("INSERT INTO events VALUES (?, ?, ?, ?)", [now, object_id, status.value, detail])

    def statuses(self) -> pd.DataFrame:
        return self._exec("SELECT * FROM object_status ORDER BY object_id", fetch=True)

    def events(self, limit: int = 200) -> pd.DataFrame:
        return self._exec(f"SELECT * FROM events ORDER BY ts DESC LIMIT {int(limit)}", fetch=True)


def snapshot(df: pd.DataFrame) -> dict:
    """Headline monitoring KPIs from the status table."""
    total = len(df)
    st = df["status"].map(ObjectStatus) if total else pd.Series(dtype=object)

    def reached(stage: ObjectStatus) -> int:
        idx = ORDER.index(stage)
        return int(sum(1 for s in st if s != ObjectStatus.FAILED and ORDER.index(s) >= idx))

    weighted = round(100 * sum(STAGE_WEIGHT[s] for s in st) / total, 1) if total else 0.0
    return {
        "total": total,
        "assessed": reached(ObjectStatus.ASSESSED) + int((st == ObjectStatus.FAILED).sum()),
        "converted": reached(ObjectStatus.CONVERTED),
        "migrated": reached(ObjectStatus.MIGRATED),
        "validated": reached(ObjectStatus.VALIDATED),
        "failed": int((st == ObjectStatus.FAILED).sum()),
        "completion_pct": weighted,
        "strict_completion_pct": round(100 * reached(ObjectStatus.VALIDATED) / total, 1) if total else 0.0,
    }
