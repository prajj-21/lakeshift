"""End-to-end tests against the local DuckDB source estates and lakehouse target."""
from dataclasses import replace

from accelerator.models import CheckStatus
from accelerator.reporting import csv_exports, csv_zip, pdf_report
from accelerator.validation import validation_df

EXPECTED = {
    "acme-analytics.retail.order_items": "FAIL",          # skipped extract file
    "crm.public.contacts": "FAIL",                         # case-folded CITEXT values
    "crm.public.activities": "FAIL",                       # INTERVAL cast to NULL
    "FINANCE_DW.CORE.GL_TRANSACTIONS": "NEEDS REVIEW",     # DECIMAL landed as DOUBLE
}


def test_discovery_finds_full_estate(demo_result):
    inv = demo_result.inventory
    assert len(inv.tables) == 12 and len(inv.sql_objects) == 18
    assert all(c["ok"] for c in inv.connections)
    cols = inv.columns_df()
    assert cols["null_count"].notna().all() and cols["distinct_count"].notna().all()


def test_demo_defects_are_detected_exactly(demo_result):
    got = {v.object_id: v.status.value for v in demo_result.validations}
    for obj, status in EXPECTED.items():
        assert got[obj] == status, obj
    others = {k: v for k, v in got.items() if k not in EXPECTED}
    assert others and set(others.values()) == {"PASS"}


def test_failure_reasons_are_specific(demo_result):
    by = {v.object_id: v for v in demo_result.validations}
    items = by["acme-analytics.retail.order_items"]
    row = next(c for c in items.checks if c.check == "Row count")
    assert row.status == CheckStatus.FAIL and "-36" in row.detail
    contacts = by["crm.public.contacts"]
    assert any(e["column"] == "email" for e in contacts.examples)
    acts = by["crm.public.activities"]
    assert "duration: 0→100" in next(c for c in acts.checks if c.check == "Null counts").detail


def test_clean_run_validates_everything(clean_result):
    statuses = {v.status for v in clean_result.validations}
    assert statuses == {CheckStatus.PASS}
    assert len(clean_result.validations) == 12


def test_deferred_table_is_not_validated(demo_result):
    skipped = [m.object_id for m in demo_result.migration if m.status == "SKIPPED"]
    assert skipped == ["FINANCE_DW.CORE.BUDGETS"]


def test_monitoring_counts_are_consistent(demo_result):
    m = demo_result.monitoring
    assert m["total"] == 27
    assert m["validated"] <= m["migrated"] <= m["converted"] <= m["assessed"] <= m["total"]
    assert 0 <= m["strict_completion_pct"] <= m["completion_pct"] <= 100


def test_pipeline_is_deterministic(settings):
    from accelerator.pipeline import run_pipeline
    a = run_pipeline(settings)
    b = run_pipeline(replace(settings, data_dir=settings.data_dir.parent / "again"))
    assert a.assessment.readiness_score == b.assessment.readiness_score
    va, vb = validation_df(a.validations), validation_df(b.validations)
    assert va[["object", "status"]].equals(vb[["object", "status"]])
    ca = [c.source for v in a.validations for c in v.checks if c.check == "Checksum"]
    cb = [c.source for v in b.validations for c in v.checks if c.check == "Checksum"]
    assert ca == cb


def test_reports_are_generated(demo_result):
    exports = csv_exports(demo_result)
    assert {"source_inventory", "complexity_assessment", "conversion_results", "validation_summary",
            "risk_register", "recommendations"} <= set(exports)
    assert csv_zip(demo_result)[:2] == b"PK"
    pdf = pdf_report(demo_result)
    assert pdf[:4] == b"%PDF" and len(pdf) > 5000


def test_cli_convert(tmp_path, capsys):
    from accelerator.cli import main
    f = tmp_path / "q.sql"
    f.write_text("SELECT NVL(a, 0) FROM t")
    assert main(["convert", str(f), "--dialect", "snowflake"]) == 0
    assert "COALESCE" in capsys.readouterr().out
