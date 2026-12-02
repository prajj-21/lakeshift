"""Command-line entry point.

    python -m accelerator.cli run            # full pipeline, writes reports/
    python -m accelerator.cli convert FILE --dialect snowflake
    python -m accelerator.cli seed           # (re)build the sample estate
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import load_settings
from .models import Platform


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lakeshift", description="Cloud-to-Lakehouse Migration Accelerator")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="Run discovery → validation and write reports")
    run.add_argument("--live", action="store_true", help="Use live source connectors where configured")
    run.add_argument("--databricks", action="store_true", help="Load into Databricks if configured")
    conv = sub.add_parser("convert", help="Convert one SQL file to Databricks SQL")
    conv.add_argument("file", type=Path)
    conv.add_argument("--dialect", choices=[p.value for p in Platform], required=True)
    sub.add_parser("seed", help="Rebuild the reproducible sample estate")
    args = parser.parse_args(argv)
    settings = load_settings()

    if args.cmd == "seed":
        from .sample_data.generator import build_sample_sources
        paths = build_sample_sources(settings.data_dir, settings.random_seed, force=True)
        print(json.dumps({p.value: str(v) for p, v in paths.items()}, indent=2))
        return 0

    if args.cmd == "convert":
        from .conversion import DISCLAIMER, convert_sql
        r = convert_sql(args.file.read_text(), Platform(args.dialect), args.file.stem)
        print(f"-- status: {r.status}   confidence: {r.confidence}%\n-- {DISCLAIMER}")
        for f in r.findings:
            print(f"-- [{f.severity.value}] {f.rule_id}: {f.message}{' (auto-fixed)' if f.auto_fixed else ''}")
        print(r.converted_sql)
        return 0 if r.status != "BLOCKED" else 2

    from .pipeline import run_pipeline
    from .reporting import csv_exports, pdf_report
    r = run_pipeline(settings, prefer_live=args.live, prefer_databricks=args.databricks)
    out = settings.report_dir
    out.mkdir(parents=True, exist_ok=True)
    for name, df in csv_exports(r).items():
        df.to_csv(out / f"{name}.csv", index=False)
    (out / "executive_report.pdf").write_bytes(pdf_report(r))
    print(json.dumps({"readiness": r.assessment.readiness_score, "band": r.assessment.readiness_band,
                      **r.monitoring, "reports": str(out)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
