from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from ui import FAIL, PASS, REVIEW, RULE, TEAL, color_status, header, kpis, style_fig

from accelerator.assessment import RULES


def render(r) -> None:
    a = r.assessment
    header("Migration assessment", "Deterministic complexity scoring for every table and SQL object. "
                                   "Each point is traceable to a published rule.")
    df = a.df()
    kpis([("Objects assessed", len(df), "tables, views, queries, procedures"),
          ("Low complexity", int((df.complexity == "LOW").sum()), "0–2 points", PASS),
          ("Medium complexity", int((df.complexity == "MEDIUM").sum()), "3–5 points", REVIEW),
          ("High complexity", int((df.complexity == "HIGH").sum()), f"{int(df.blocked.sum())} blocked", FAIL)])

    left, right = st.columns([1, 1.3])
    with left:
        fig = go.Figure(go.Indicator(
            mode="gauge+number", value=a.readiness_score, number={"suffix": " / 100", "font": {"size": 34}},
            gauge={"axis": {"range": [0, 100], "tickcolor": RULE}, "bar": {"color": TEAL, "thickness": 0.28},
                   "steps": [{"range": [0, 50], "color": "#F3DCD9"}, {"range": [50, 75], "color": "#F6E9D2"},
                             {"range": [75, 100], "color": "#DCEBE1"}], "borderwidth": 0}))
        fig.update_layout(title=f"Estate readiness · {a.readiness_band}")
        st.plotly_chart(style_fig(fig, 280), width="stretch")
    with right:
        fig = go.Figure()
        for kind_df_kind in ["TABLE", "VIEW", "QUERY", "PROCEDURE"]:
            sub = df[df.kind == kind_df_kind]
            if len(sub):
                fig.add_box(y=sub.points, name=kind_df_kind.title(), boxpoints="all", jitter=0.4, pointpos=0,
                            marker_color=TEAL, line_color=RULE, hovertext=sub.name)
        fig.add_hrect(y0=-0.5, y1=2.5, fillcolor=PASS, opacity=0.06, line_width=0)
        fig.add_hrect(y0=2.5, y1=5.5, fillcolor=REVIEW, opacity=0.06, line_width=0)
        fig.add_hrect(y0=5.5, y1=max(df.points.max(), 6) + 1, fillcolor=FAIL, opacity=0.06, line_width=0)
        fig.update_layout(title="Complexity points by object type (bands: low · medium · high)",
                          showlegend=False, yaxis_title="points")
        st.plotly_chart(style_fig(fig, 280), width="stretch")

    st.subheader("Readiness by platform")
    st.dataframe(color_status(a.by_platform, "band"), hide_index=True, width="stretch")

    st.subheader("Object assessment")
    f1, f2, f3 = st.columns(3)
    plat = f1.multiselect("Platform", sorted(df.platform.unique()), default=sorted(df.platform.unique()))
    kinds = f2.multiselect("Kind", sorted(df.kind.unique()), default=sorted(df.kind.unique()))
    levels = f3.multiselect("Complexity", ["LOW", "MEDIUM", "HIGH"], default=["LOW", "MEDIUM", "HIGH"])
    view = df[df.platform.isin(plat) & df.kind.isin(kinds) & df.complexity.isin(levels)] \
        .sort_values(["points"], ascending=False)
    st.dataframe(color_status(view, "complexity"), hide_index=True, width="stretch",
                 column_config={"reasons": st.column_config.TextColumn("Scoring reasons", width="large")})

    pick = st.selectbox("Explain one object", view.object_id.tolist())
    if pick:
        o = a.get(pick)
        st.markdown(f"**{o.object_id}** · {o.object_kind.title()} · **{o.points} points → {o.complexity.value}**")
        for reason in o.reasons or ["No risk factors found."]:
            st.markdown(f"- {reason}")
        for b in o.blockers:
            st.error(b)

    with st.expander("Scoring rules (transparent and deterministic)"):
        st.dataframe(pd.DataFrame(RULES, columns=["Rule", "Applies to", "Points", "Description"]),
                     hide_index=True, width="stretch")
