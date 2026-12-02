"""Landing normalisation shared by the loader and the validator.

Live drivers return rich Python objects (psycopg: dict for JSONB, list for
arrays, timedelta for INTERVAL, tz-aware datetimes for TIMESTAMPTZ). The
lakehouse lands these as text/UTC values. Using one function on both sides
guarantees that a faithful load validates as equal.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import numpy as np
import pandas as pd


def format_interval(td) -> str:
    total = int(pd.Timedelta(td).total_seconds())
    sign = "-" if total < 0 else ""
    total = abs(total)
    return f"{sign}{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


def landing_value(v):
    """Python value → the value the lakehouse lands for it."""
    if isinstance(v, (dict, list, tuple)):
        return json.dumps(v, default=str)
    if isinstance(v, np.ndarray):
        return json.dumps(v.tolist(), default=str)
    if isinstance(v, (timedelta, pd.Timedelta)):
        return format_interval(v)
    if isinstance(v, (datetime, pd.Timestamp)) and getattr(v, "tzinfo", None) is not None:
        return pd.Timestamp(v).tz_convert("UTC").tz_localize(None)
    return v


def to_landing(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        s = out[col]
        if isinstance(s.dtype, pd.DatetimeTZDtype):
            out[col] = s.dt.tz_convert("UTC").dt.tz_localize(None)
        elif pd.api.types.is_timedelta64_dtype(s):
            out[col] = s.map(lambda v: None if pd.isna(v) else format_interval(v)).astype(object)
        elif s.dtype == object:
            out[col] = s.map(landing_value)
    return out
