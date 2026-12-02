from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from ui import FAIL, MUTED, PASS, REVIEW, TEAL, color_status, dependency_graph, header, kpis, style_fig

from accelerator.planner import plan_df

PRIORITY_COLOR = {"P1": PASS, "P2": TEAL, "P3": REVIEW, "BLOCKED": FAIL}


def render(r) -> None:
    header("Migration planner", "A dependency-ordered execution plan: waves, priorities, blockers, effort and "
                                "the validation each object needs before sign-off.")
    df = plan_df(r.plan)
    kpis([("Dependency waves", int(df.wave.max()), "objects move only after their dependencies"),
          ("Migrate first (P1)", int((df.priority == "P1").sum()), "foundational, low risk", PASS),
          ("Blocked", int((df.priority == "BLOCKED").sum()), "need redesign first", FAIL),
          ("Indicative effort", f"{int(df.effort_hours.sum()):,} h",
           f"≈ {df.effort_hours.sum() / 8:,.0f} person-days (heuristic)")])

    st.subheader("Wave timeline")
    fig = go.Figure()
    cum = {}
    for p in r.plan:
        start = cum.get(p.wave, 0)
        fig.add_bar(y=[f"Wave {p.wave}"], x=[p.effort_hours], base=[start], orientation="h",
                    marker_color=PRIORITY_COLOR.get(p.priority, MUTED), marker_line=dict(color="white", width=1.5),
                    name=p.priority, legendgroup=p.priority, showlegend=False,
                    hovertext=f"{p.object_id}<br>{p.priority} · {p.complexity} · {p.effort_hours} h", hoverinfo="text")
        cum[p.wave] = start + p.effort_hours
    for pr, color in PRIORITY_COLOR.items():
        fig.add_bar(y=[None], x=[None], marker_color=color, name=pr, legendgroup=pr)
    fig.update_layout(barmode="overlay", xaxis_title="effort hours (stacked per object)",
                      yaxis=dict(autorange="reversed"))
    st.plotly_chart(style_fig(fig, 260), width="stretch")

    st.subheader("Execution sequence")
    f1, f2 = st.columns(2)
    pri = f1.multiselect("Priority", ["P1", "P2", "P3", "BLOCKED"], default=["P1", "P2", "P3", "BLOCKED"])
    waves = f2.multiselect("Wave", sorted(df.wave.unique()), default=sorted(df.wave.unique()))
    view = df[df.priority.isin(pri) & df.wave.isin(waves)]
    st.dataframe(color_status(view, "priority", "complexity"), hide_index=True, width="stretch",
                 column_config={"validation": st.column_config.TextColumn("Validation required", width="large"),
                                "rationale": st.column_config.TextColumn(width="medium")})

    blocked = df[df.blockers != "—"]
    st.subheader("Blockers")
    if len(blocked):
        st.dataframe(blocked[["object_id", "priority", "blockers"]], hide_index=True, width="stretch")
    else:
        st.success("No blockers.")

    st.subheader("Dependency map")
    nodes = pd.DataFrame([{"object_id": p.object_id, "layer": p.wave,
                           "label": p.object_id.split(".")[-1].split(":")[-1],
                           "color": PRIORITY_COLOR.get(p.priority, MUTED),
                           "hover": f"{p.object_id}<br>{p.priority}"} for p in r.plan])
    edges = [(p.object_id, d) for p in r.plan for d in p.depends_on]
    st.plotly_chart(dependency_graph(nodes, edges, "Objects by wave (colour = priority)"), width="stretch")
    st.download_button("Download plan (CSV)", df.to_csv(index=False), file_name="migration_plan.csv")
