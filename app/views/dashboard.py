from __future__ import annotations

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from ui import FAIL, PASS, REVIEW, color_status, header, kpis, lifecycle_track, style_fig


def render(r) -> None:
    a, m = r.assessment, r.monitoring
    header("Executive dashboard",
           f"{len(r.inventory.tables)} tables and {len(r.inventory.sql_objects)} SQL objects across "
           f"{len(a.by_platform)} source platforms, assessed and moved toward Databricks.")

    conv_ok = sum(x.status == "AUTO-CONVERTED" for x in r.conversions)
    passed = sum(v.status.value == "PASS" for v in r.validations)
    band_color = PASS if a.readiness_score >= 75 else REVIEW if a.readiness_score >= 50 else FAIL
    kpis([("Readiness score", f"{a.readiness_score}/100", a.readiness_band, band_color),
          ("Lifecycle completion", f"{m['completion_pct']}%", f"{m['strict_completion_pct']}% fully validated"),
          ("SQL auto-converted", f"{conv_ok}/{len(r.conversions)}", "no issues found"),
          ("Tables passing validation", f"{passed}/{len(r.validations)}", "of tables loaded so far", PASS),
          ("Failed or blocked", m["failed"], "need action", FAIL if m["failed"] else PASS)])

    st.subheader("Where every object stands")
    lifecycle_track(m)

    left, right = st.columns([1.15, 1])
    with left:
        df = a.by_platform
        fig = go.Figure()
        for col, color, name in (("low", PASS, "Low"), ("medium", REVIEW, "Medium"), ("high", FAIL, "High")):
            fig.add_bar(y=df["platform"], x=df[col], name=name, orientation="h", marker_color=color)
        fig.update_layout(barmode="stack", title="Complexity by source platform (objects)")
        st.plotly_chart(style_fig(fig, 300), width="stretch")
    with right:
        counts = pd.Series([v.status.value for v in r.validations]).value_counts()
        order = ["PASS", "NEEDS REVIEW", "FAIL"]
        fig = go.Figure(go.Bar(x=[counts.get(s, 0) for s in order], y=order, orientation="h",
                               marker_color=[PASS, REVIEW, FAIL], text=[counts.get(s, 0) for s in order],
                               textposition="outside"))
        fig.update_layout(title="Validation outcomes (tables loaded)", yaxis=dict(autorange="reversed"))
        st.plotly_chart(style_fig(fig, 300), width="stretch")

    left, right = st.columns([1, 1])
    with left:
        st.subheader("Readiness by platform")
        st.dataframe(color_status(a.by_platform.rename(columns=str.capitalize), "Band"), hide_index=True,
                     width="stretch")
    with right:
        st.subheader("Next steps")
        for rec in r.recommendations[:4]:
            st.markdown(f'<div class="ls-rec"><b>{html.escape(rec["action"])}</b><br>'
                        f'<span>{html.escape(rec["why"])}</span></div>', unsafe_allow_html=True)
        st.caption("Full recommendations, the risk register and downloads are on Reports & Recommendations.")
