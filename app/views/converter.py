from __future__ import annotations

import pandas as pd
import streamlit as st
from ui import color_status, header, note, pill

from accelerator.conversion import DISCLAIMER, convert_sql
from accelerator.models import Platform

EXAMPLE = {
    Platform.SNOWFLAKE: "SELECT IFF(amount > 0, 'debit', 'credit') AS side, NVL(currency, 'USD') AS ccy,\n"
                        "       DATEADD(day, 30, txn_date) AS due\nFROM finance_dw.core.gl_transactions\n"
                        "QUALIFY ROW_NUMBER() OVER (PARTITION BY account_id ORDER BY txn_date DESC) = 1;",
    Platform.BIGQUERY: "SELECT customer_id, SAFE_DIVIDE(SUM(total_amount), COUNT(*)) AS avg_order,\n"
                       "       FORMAT_DATE('%Y-%m', DATE(order_ts)) AS month\n"
                       "FROM `acme-analytics.retail.orders` GROUP BY 1, 3;",
    Platform.POSTGRES: "SELECT DISTINCT ON (account_id) account_id, stage, amount\nFROM public.opportunities\n"
                       "WHERE close_date > now() - interval '30 days'\nORDER BY account_id, close_date DESC;",
}


def _show(res) -> None:
    c = st.columns([1, 1, 1, 1])
    c[0].markdown(f"Status<br>{pill(res.status)}", unsafe_allow_html=True)
    c[1].metric("Confidence", f"{res.confidence}%")
    c[2].metric("Unsupported / manual", len(res.unsupported))
    c[3].metric("Auto-fixed", sum(f.auto_fixed for f in res.findings))
    note(DISCLAIMER)
    left, right = st.columns(2)
    with left:
        st.markdown(f"**Original · {res.platform.label}**")
        st.code(res.original_sql.strip(), language="sql")
    with right:
        st.markdown("**Converted · Databricks SQL**")
        st.code(res.converted_sql.strip() or "-- nothing generated", language="sql")
        st.download_button("Download converted SQL", res.converted_sql, file_name=f"{res.name}_databricks.sql",
                           mime="text/plain", disabled=not res.converted_sql.strip())
    st.markdown("**Findings and manual interventions**")
    if res.findings:
        fdf = pd.DataFrame([f.as_dict() for f in res.findings])
        fdf["auto_fixed"] = fdf["auto_fixed"].map({True: "yes", False: "—"})
        st.dataframe(color_status(fdf, "severity"), hide_index=True, width="stretch",
                     column_config={"recommendation": st.column_config.TextColumn(width="large")})
    else:
        st.success("No incompatibilities detected by the rule pack.")
    m = res.metrics
    st.caption(f"Structure: {m.statements} statement(s), {m.joins} joins, subquery depth {m.max_subquery_depth}, "
               f"{m.window_functions} window functions, {m.ctes} CTEs, {m.aggregates} aggregates, "
               f"{m.case_expressions} CASE expressions. References: {', '.join(m.referenced_tables) or 'none'}.")


def render(r) -> None:
    header("SQL converter", "SQLGlot transpiles to Databricks SQL; a deterministic rule pack catches what "
                            "transpilation alone gets wrong, auto-fixes what it safely can and flags the rest.")
    tabs = st.tabs(["Estate conversion", "Convert your SQL", "Generated table DDL"])
    with tabs[0]:
        summary = pd.DataFrame([c.summary_row() for c in r.conversions])
        c = st.columns(4)
        for col, status in zip(c, ["AUTO-CONVERTED", "NEEDS REVIEW", "MANUAL INTERVENTION", "BLOCKED"]):
            col.metric(status.title(), int((summary.status == status).sum()))
        st.dataframe(color_status(summary, "status"), hide_index=True, width="stretch",
                     column_config={"confidence": st.column_config.ProgressColumn("Confidence", min_value=0,
                                                                                  max_value=100, format="%d%%")})
        names = [f"{c.platform.label} · {c.name}" for c in r.conversions]
        pick = st.selectbox("Open a conversion report", names)
        _show(r.conversions[names.index(pick)])
    with tabs[1]:
        dialect = st.selectbox("Source dialect", list(Platform), format_func=lambda p: p.label)
        sql = st.text_area("Source SQL", EXAMPLE[dialect], height=200, key=f"sql_{dialect.value}")
        if st.button("Convert to Databricks SQL", type="primary"):
            if sql.strip():
                _show(convert_sql(sql, dialect, "ad_hoc"))
            else:
                st.warning("Paste a SQL statement to convert.")
    with tabs[2]:
        st.markdown("Delta table definitions generated from the discovered schema and the type engine. "
                    "Non-exact mappings are documented in column comments.")
        t = st.selectbox("Table", list(r.table_ddl))
        st.code(r.table_ddl[t], language="sql")
        st.download_button("Download all DDL", "\n\n".join(r.table_ddl.values()), file_name="lakehouse_ddl.sql")
