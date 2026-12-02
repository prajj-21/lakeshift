from datetime import date, datetime
from decimal import Decimal

import numpy as np
import pandas as pd

from accelerator.validation import canonical, type_family


def test_numbers_canonicalise_across_engines():
    assert canonical(3) == canonical(3.0) == canonical(Decimal("3.00")) == canonical(np.int64(3)) == "3"
    assert canonical(12.5) == canonical(Decimal("12.50")) == "12.5"
    assert canonical(-0.0) == "0"


def test_missing_values_are_equal():
    assert canonical(None) == canonical(float("nan")) == canonical(pd.NA) == canonical(pd.NaT) == "\\N"


def test_dates_compare_equal_across_drivers():
    assert canonical(pd.Timestamp("2024-01-01"), "date") == canonical(date(2024, 1, 1), "date") == "2024-01-01"
    assert canonical(datetime(2024, 1, 1, 5), "timestamp") == canonical(pd.Timestamp("2024-01-01 05:00"), "timestamp")


def test_type_family_complex_types_are_not_integers():
    assert type_family("STRUCT<points: BIGINT>")[0] == "string"
    assert type_family("DECIMAL(18,2)") == ("decimal", 18, 2)
    assert type_family("BIGINT")[0] == "integer"


def test_landing_normalisation_matches_validator():
    from datetime import timedelta, timezone

    from accelerator.normalize import to_landing
    df = pd.DataFrame({"j": [{"tier": "pro"}], "a": [["x", "y"]], "d": [timedelta(minutes=30)],
                       "t": [datetime(2024, 1, 1, 12, tzinfo=timezone.utc)]})
    landed = to_landing(df).iloc[0]
    assert landed["j"] == '{"tier": "pro"}' and landed["a"] == '["x", "y"]' and landed["d"] == "00:30:00"
    for col in df.columns:   # source object vs landed value canonicalise identically
        fam = "timestamp" if col == "t" else None
        assert canonical(df.iloc[0][col], fam) == canonical(landed[col], fam)
