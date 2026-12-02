"""Executive reporting: CSV bundle and a PDF report built with ReportLab."""
from __future__ import annotations

import io
import zipfile
from datetime import datetime

import pandas as pd
from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .assessment import RULES
from .conversion import DISCLAIMER
from .models import CheckStatus, Complexity
from .pipeline import PipelineResult
from .planner import plan_df
from .validation import checks_df, validation_df

INK = colors.HexColor("#13293D")
TEAL = colors.HexColor("#1B6F75")
PAPER = colors.HexColor("#F3F6F5")
RULE = colors.HexColor("#C9D3D1")
STATUS = {"PASS": colors.HexColor("#2F7D4F"), "NEEDS REVIEW": colors.HexColor("#B7791F"),
          "FAIL": colors.HexColor("#B23A2E"), "BLOCKED": colors.HexColor("#B23A2E"),
          "AUTO-CONVERTED": colors.HexColor("#2F7D4F"), "MANUAL INTERVENTION": colors.HexColor("#B23A2E"),
          "P1": colors.HexColor("#2F7D4F")}

# Built-in PDF fonts lack these glyphs; replace them so nothing renders as a black box.
_GLYPHS = {"→": "->", "≥": ">=", "≤": "<=", "×": "x", "−": "-", "…": "...", "✓": "ok", "✗": "x", "∅": "null"}


def pdf_safe(text) -> str:
    s = str(text)
    for k, v in _GLYPHS.items():
        s = s.replace(k, v)
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ----------------------------------------------------------------- data
def risk_register(r: PipelineResult) -> pd.DataFrame:
    rows = []
    for c in r.conversions:
        if c.status == "BLOCKED":
            rows.append({"risk": f"{c.name} cannot be converted automatically", "category": "Conversion",
                         "impact": "High", "likelihood": "Certain",
                         "mitigation": c.unsupported[0].recommendation if c.unsupported else "Redesign"})
    for v in r.validations:
        if v.status == CheckStatus.FAIL:
            rows.append({"risk": f"Data defect in {v.object_id}", "category": "Data quality", "impact": "High",
                         "likelihood": "Observed", "mitigation": "Root-cause the load, reload and re-validate"})
    for o in r.assessment.objects:
        if o.object_kind == "TABLE" and o.complexity == Complexity.HIGH:
            rows.append({"risk": f"{o.object_id} is large and type-sensitive", "category": "Cut-over",
                         "impact": "Medium", "likelihood": "Likely",
                         "mitigation": "Incremental backfill, partition-level validation, rehearsed cut-over"})
    if any("JSON" in f.rule_id or "VARIANT" in f.message for c in r.conversions for f in c.findings):
        rows.append({"risk": "Semi-structured data semantics differ (JSON/VARIANT)", "category": "Semantics",
                     "impact": "Medium", "likelihood": "Likely",
                     "mitigation": "Pin the target runtime; compare JSON path results on samples"})
    return pd.DataFrame(rows, columns=["risk", "category", "impact", "likelihood", "mitigation"])


def csv_exports(r: PipelineResult) -> dict[str, pd.DataFrame]:
    conv = pd.DataFrame([c.summary_row() for c in r.conversions])
    findings = pd.DataFrame([{"object": c.name, "platform": c.platform.label, **f.as_dict()}
                             for c in r.conversions for f in c.findings])
    return {
        "source_inventory": r.inventory.tables_df(),
        "column_inventory": r.inventory.columns_df(),
        "dependencies": r.inventory.dependencies_df(r.conversions),
        "complexity_assessment": r.assessment.df(),
        "readiness_by_platform": r.assessment.by_platform,
        "conversion_results": conv,
        "conversion_findings": findings,
        "migration_plan": plan_df(r.plan),
        "validation_summary": validation_df(r.validations),
        "validation_checks": checks_df(r.validations),
        "migration_status": r.status,
        "risk_register": risk_register(r),
        "recommendations": pd.DataFrame(r.recommendations),
        "scoring_rules": pd.DataFrame(RULES, columns=["rule", "applies_to", "points", "description"]),
    }


def csv_zip(r: PipelineResult) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, df in csv_exports(r).items():
            zf.writestr(f"{name}.csv", df.to_csv(index=False))
    return buf.getvalue()


# ----------------------------------------------------------------- PDF
def _styles():
    base = dict(fontName="Helvetica", textColor=INK, alignment=TA_LEFT)
    return {
        "title": ParagraphStyle("title", fontSize=22, leading=27, fontName="Helvetica-Bold", textColor=INK),
        "sub": ParagraphStyle("sub", fontSize=11, leading=15, textColor=TEAL, fontName="Helvetica"),
        "h2": ParagraphStyle("h2", fontSize=14, leading=18, fontName="Helvetica-Bold", textColor=INK,
                             spaceBefore=10, spaceAfter=6),
        "body": ParagraphStyle("body", fontSize=9.5, leading=13.5, **base),
        "small": ParagraphStyle("small", fontSize=7.5, leading=10, **base),
        "cell": ParagraphStyle("cell", fontSize=7.5, leading=9.5, **base),
        "kpi": ParagraphStyle("kpi", fontSize=20, leading=23, fontName="Helvetica-Bold", textColor=TEAL),
        "kpil": ParagraphStyle("kpil", fontSize=8, leading=10, **base),
    }


def _table(df: pd.DataFrame, widths: list[float], st, status_col: str | None = None) -> Table:
    data = [[Paragraph(f"<b>{pdf_safe(c)}</b>", st["cell"]) for c in df.columns]]
    for _, row in df.iterrows():
        data.append([Paragraph(pdf_safe(v), st["cell"]) for v in row.values])
    t = Table(data, colWidths=widths, repeatRows=1)
    style = [("BACKGROUND", (0, 0), (-1, 0), PAPER), ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
             ("LINEBELOW", (0, 1), (-1, -1), 0.25, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if status_col:
        idx = list(df.columns).index(status_col)
        for i, v in enumerate(df[status_col].tolist(), start=1):
            c = STATUS.get(str(v))
            if c:
                style.append(("TEXTCOLOR", (idx, i), (idx, i), c))
    t.setStyle(TableStyle(style))
    return t


def _complexity_chart(r: PipelineResult) -> Drawing:
    df = r.assessment.by_platform
    d = Drawing(170 * mm, 45 * mm)
    ch = HorizontalBarChart()
    ch.x, ch.y, ch.width, ch.height = 30 * mm, 6 * mm, 130 * mm, 34 * mm
    ch.data = [df["low"].tolist(), df["medium"].tolist(), df["high"].tolist()]
    ch.categoryAxis.categoryNames = df["platform"].tolist()
    ch.categoryAxis.labels.fontName = "Helvetica"
    ch.valueAxis.valueMin = 0
    ch.valueAxis.labels.fontName = "Helvetica"
    ch.categoryAxis.style = "stacked"
    for i, c in enumerate([STATUS["PASS"], STATUS["NEEDS REVIEW"], STATUS["FAIL"]]):
        ch.bars[i].fillColor = c
        ch.bars[i].strokeColor = None
    d.add(ch)
    for i, (lab, c) in enumerate([("Low", STATUS["PASS"]), ("Medium", STATUS["NEEDS REVIEW"]), ("High", STATUS["FAIL"])]):
        x = 32 * mm + i * 38 * mm
        d.add(Rect(x, 42 * mm, 3 * mm, 3 * mm, fillColor=c, strokeColor=None))
        d.add(String(x + 4.5 * mm, 42.4 * mm, f"{lab} complexity", fontName="Helvetica", fontSize=8, fillColor=INK))
    return d


def pdf_report(r: PipelineResult) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=18 * mm, bottomMargin=16 * mm,
                            title="Lakehouse Migration Assessment", author="Lakeshift Migration Accelerator")
    a, m = r.assessment, r.monitoring
    vdf = validation_df(r.validations)
    conv = pd.DataFrame([c.summary_row() for c in r.conversions])
    story = [
        Paragraph("Lakehouse migration assessment", st["title"]),
        Paragraph(f"{len(r.inventory.tables)} tables and {len(r.inventory.sql_objects)} SQL objects across "
                  f"{len(a.by_platform)} source platforms &nbsp;|&nbsp; generated "
                  f"{datetime.now():%d %b %Y %H:%M}", st["sub"]),
        Spacer(1, 8 * mm),
    ]
    kpis = [(f"{a.readiness_score}", f"Readiness score<br/>{a.readiness_band}"),
            (f"{m['completion_pct']}%", "Lifecycle completion<br/>(weighted)"),
            (f"{m['validated']}/{m['total']}", "Objects validated"),
            (f"{m['failed']}", "Failed or blocked")]
    kt = Table([[Paragraph(v, st["kpi"]) for v, _ in kpis], [Paragraph(lab, st["kpil"]) for _, lab in kpis]],
               colWidths=[43 * mm] * 4)
    kt.setStyle(TableStyle([("LINEBEFORE", (1, 0), (-1, -1), 0.5, RULE), ("LEFTPADDING", (0, 0), (-1, -1), 6)]))
    story += [kt, Spacer(1, 6 * mm)]

    story.append(Paragraph("Executive summary", st["h2"]))
    passed = (vdf["status"] == "PASS").sum() if len(vdf) else 0
    blocked = sum(c.status == "BLOCKED" for c in r.conversions)
    hours = sum(p.effort_hours for p in r.plan)
    story.append(Paragraph(
        f"The estate scores <b>{a.readiness_score}/100</b> ({pdf_safe(a.readiness_band.lower())}). "
        f"{sum(c.status == 'AUTO-CONVERTED' for c in r.conversions)} of {len(r.conversions)} SQL objects converted "
        f"without findings; {blocked} need redesign before they can move. Of {len(r.validations)} tables loaded, "
        f"{passed} passed every validation check. The plan sequences {len(r.plan)} objects into "
        f"{max(p.wave for p in r.plan)} dependency waves with an indicative {hours:,} engineering hours "
        f"(heuristic estimate, excluding testing and cut-over).", st["body"]))

    story.append(Paragraph("Readiness by platform", st["h2"]))
    story.append(_table(a.by_platform, [28 * mm, 16 * mm, 14 * mm, 16 * mm, 14 * mm, 16 * mm, 20 * mm, 40 * mm], st))
    story.append(Spacer(1, 3 * mm))
    story.append(_complexity_chart(r))

    story.append(Paragraph("Top migration risks", st["h2"]))
    full = risk_register(r)
    story.append(_table(full.head(8), [52 * mm, 22 * mm, 15 * mm, 18 * mm, 67 * mm], st))
    if len(full) > 8:
        story.append(Paragraph(f"{len(full) - 8} further risks are listed in risk_register.csv.", st["small"]))

    story.append(Paragraph("SQL conversion results", st["h2"]))
    story.append(Paragraph(pdf_safe(DISCLAIMER), st["small"]))
    story.append(Spacer(1, 2 * mm))
    cv = conv[["object", "platform", "object_type", "status", "confidence", "blockers", "manual", "review"]].rename(
        columns={"object_type": "type", "confidence": "score", "blockers": "block"})
    story.append(_table(cv, [38 * mm, 22 * mm, 22 * mm, 36 * mm, 14 * mm, 13 * mm, 15 * mm, 14 * mm], st, "status"))

    story.append(Paragraph("Validation summary", st["h2"]))
    if len(vdf):
        vt = vdf[["object", "status", "checks_passed", "failure_reasons"]].rename(
            columns={"checks_passed": "passed", "failure_reasons": "reasons"})
        story.append(_table(vt, [56 * mm, 22 * mm, 13 * mm, 83 * mm], st, "status"))
    pending = [x for x in r.migration if x.status != "MIGRATED"]
    if pending:
        story.append(Spacer(1, 2 * mm))
        story.append(Paragraph("Not yet loaded: " + "; ".join(f"{p.object_id} ({pdf_safe(p.detail)})" for p in pending),
                               st["small"]))

    story.append(Paragraph("Migration sequence (first 12)", st["h2"]))
    pdf_plan = plan_df(r.plan)[["sequence", "wave", "object_id", "priority", "complexity", "effort_hours"]].head(12) \
        .rename(columns={"sequence": "step", "effort_hours": "hours"})
    story.append(_table(pdf_plan, [16 * mm, 14 * mm, 70 * mm, 22 * mm, 24 * mm, 28 * mm], st, "priority"))

    story.append(KeepTogether([Paragraph("Recommended next steps", st["h2"])] + [
        Paragraph(f"<b>{i}. {pdf_safe(x['action'])}</b><br/>{pdf_safe(x['why'])}", st["body"])
        for i, x in enumerate(r.recommendations, start=1)]))
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph("Method: complexity points and readiness follow published deterministic rules "
                           "(scoring_rules.csv). Validation compares counts, schema, nulls, distincts, aggregates, an "
                           "order-independent row checksum and a keyed record diff. Effort figures are planning "
                           "heuristics.", st["small"]))

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(TEAL)
        canvas.drawString(18 * mm, 9 * mm, "Lakeshift Migration Accelerator  |  confidential")
        canvas.drawRightString(A4[0] - 18 * mm, 9 * mm, f"Page {_doc.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
