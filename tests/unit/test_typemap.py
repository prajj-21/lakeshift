import pytest

from accelerator.models import Platform
from accelerator.typemap import compatibility_matrix, duckdb_storage_type, map_type, spark_storage_type


@pytest.mark.parametrize("platform,native,target,verdict", [
    (Platform.BIGQUERY, "INT64", "BIGINT", "EXACT"),
    (Platform.BIGQUERY, "NUMERIC", "DECIMAL(38,9)", "EXACT"),
    (Platform.BIGQUERY, "GEOGRAPHY", "STRING", "REVIEW"),
    (Platform.BIGQUERY, "JSON", "STRING", "REVIEW"),
    (Platform.SNOWFLAKE, "NUMBER(10,0)", "BIGINT", "EXACT"),
    (Platform.SNOWFLAKE, "NUMBER(18,2)", "DECIMAL(18,2)", "EXACT"),
    (Platform.SNOWFLAKE, "VARIANT", "VARIANT", "REVIEW"),
    (Platform.SNOWFLAKE, "TIMESTAMP_TZ", "TIMESTAMP", "COMPATIBLE"),
    (Platform.POSTGRES, "SERIAL", "BIGINT", "COMPATIBLE"),
    (Platform.POSTGRES, "CITEXT", "STRING", "REVIEW"),
    (Platform.POSTGRES, "TEXT[]", "ARRAY<STRING>", "COMPATIBLE"),
    (Platform.POSTGRES, "opp_stage", "STRING", "MANUAL"),
    (Platform.POSTGRES, "TIME", "STRING", "MANUAL"),
])
def test_map_type(platform, native, target, verdict):
    m = map_type(platform, native)
    assert (m.target, m.verdict) == (target, verdict)


def test_struct_types_translate_through_sqlglot():
    m = map_type(Platform.BIGQUERY, "STRUCT<tier STRING, points INT64>")
    assert m.target.startswith("STRUCT<") and "BIGINT" in m.target and m.verdict == "COMPATIBLE"


def test_storage_types():
    assert duckdb_storage_type("STRING") == "VARCHAR"
    assert duckdb_storage_type("DECIMAL(18,2)") == "DECIMAL(18,2)"
    assert spark_storage_type("VARIANT") == "STRING"
    assert spark_storage_type("BIGINT") == "BIGINT"


def test_every_mapping_has_a_note_unless_exact():
    for row in compatibility_matrix():
        if row["verdict"] in ("REVIEW", "MANUAL"):
            assert row["note"], row
