from __future__ import annotations

import html

import plotly.express as px
import streamlit as st
from state import report_files, result_key
from ui import STATUS_COLOR, color_status, header, lifecycle_track, style_fig

from accelerator.reporting import csv_exports, risk_register


def render(r) -> None:
    header("Reports and recommendations", "Migration monitoring, next steps, risks and downloadable "
                                          "reports for stakeholders.")
    m = r.monitoring
    st.subheader("Migration monitoring")
    c = st.columns(7)
    for col, (label, key) in zip(c, [("Discovered", "total"), ("Assessed", "assessed"), ("Converted", "converted"),
                                     ("Migrated", "migrated"), ("Validated", "validated"), ("Failed", "failed")]):
        col.metric(label, m[key])
    c[6].metric("Completion", f"{m['completion_pct']}%",
                help=f"Lifecycle-weighted (assessed 0.2, converted 0.4, migrated 0.7, validated 1.0). "
                     f"Strictly validated: {m['strict_completion_pct']}%.")
    lifecycle_track(m)

    left, right = st.columns([1, 1])
    with left:
        counts = r.status.groupby(["platform", "status"]).size().reset_index(name="objects")
        fig = px.bar(counts, x="platform", y="objects", color="status", color_discrete_map=STATUS_COLOR)
        fig.update_layout(title="Current status by platform", xaxis_title=None)
        st.plotly_chart(style_fig(fig, 300), width="stretch")
    with right:
        st.markdown("**Object status**")
        st.dataframe(color_status(r.status[["object_id", "kind", "status", "detail"]], "status"),
                     hide_index=True, width="stretch", height=300)

    st.subheader("Recommended next steps")
    for i, rec in enumerate(r.recommendations, start=1):
        st.markdown(f'<div class="ls-rec"><b>{i}. {html.escape(rec["action"])}</b><br>'
                    f'<span>{html.escape(rec["area"])} · {html.escape(rec["why"])}</span></div>',
                    unsafe_allow_html=True)

    st.subheader("Risk register")
    st.dataframe(risk_register(r), hide_index=True, width="stretch")

    st.subheader("Downloads")
    pdf, zipped = report_files(r, result_key(r))
    c1, c2, c3 = st.columns(3)
    c1.download_button("Executive report (PDF)", pdf, file_name="lakeshift_executive_report.pdf",
                       mime="application/pdf", type="primary", width="stretch")
    c2.download_button("All data (CSV bundle)", zipped, file_name="lakeshift_reports.zip",
                       mime="application/zip", width="stretch")
    exports = csv_exports(r)
    one = c3.selectbox("Single CSV", list(exports), label_visibility="collapsed")
    c3.download_button(f"Download {one}.csv", exports[one].to_csv(index=False), file_name=f"{one}.csv",
                       width="stretch")
    with st.expander("Activity log"):
        st.dataframe(r.events, hide_index=True, width="stretch")
