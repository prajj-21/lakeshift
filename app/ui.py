"""Shared look-and-feel: palette, CSS, status pills, charts and the lifecycle track."""
from __future__ import annotations

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

INK = "#13293D"
TEAL = "#1B6F75"
TEAL_LIGHT = "#8FC1C2"
PAPER = "#F7F9F8"
RULE = "#C9D3D1"
MUTED = "#5B6B78"
PASS, REVIEW, FAIL = "#2F7D4F", "#B7791F", "#B23A2E"

STATUS_COLOR = {
    "PASS": PASS, "VALIDATED": PASS, "AUTO-CONVERTED": PASS, "LOW": PASS, "P1": PASS, "MIGRATED": TEAL,
    "NEEDS REVIEW": REVIEW, "MEDIUM": REVIEW, "REVIEW": REVIEW, "P2": TEAL, "CONVERTED": TEAL,
    "ASSESSED": MUTED, "DISCOVERED": MUTED, "INFO": MUTED, "SKIPPED": MUTED,
    "FAIL": FAIL, "FAILED": FAIL, "BLOCKED": FAIL, "BLOCKER": FAIL, "HIGH": FAIL, "P3": REVIEW,
    "MANUAL INTERVENTION": FAIL, "MANUAL": FAIL,
}

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Public+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');
html, body, [class*="css"], .stMarkdown, .stDataFrame, button, input, textarea, select {{
  font-family: 'Public Sans', 'Segoe UI', system-ui, -apple-system, Helvetica, Arial, sans-serif;
}}
code, pre, .stCode {{ font-family: 'JetBrains Mono', 'SFMono-Regular', Consolas, monospace !important; }}
.block-container {{ padding-top: 2.2rem; max-width: 1280px; }}
h1 {{ font-weight: 700; letter-spacing: -0.02em; color: {INK}; margin-bottom: 0.1rem; }}
h2, h3 {{ font-weight: 600; letter-spacing: -0.01em; color: {INK}; }}
.ls-lede {{ color: {MUTED}; font-size: 1.02rem; max-width: 70ch; margin: 0 0 1.4rem 0; }}
[data-testid="stMetric"] {{ border-left: 3px solid {TEAL}; padding: 0.2rem 0 0.2rem 0.9rem; }}
[data-testid="stMetricValue"] {{ font-weight: 700; color: {INK}; }}
[data-testid="stMetricLabel"] p {{ color: {MUTED}; font-size: 0.85rem; }}
.ls-pill {{ display: inline-block; padding: 0.05rem 0.55rem; border-radius: 999px; font-size: 0.78rem;
  font-weight: 600; border: 1px solid currentColor; line-height: 1.5; white-space: nowrap; }}
.ls-note {{ border-left: 3px solid {REVIEW}; background: #FBF4E8; padding: 0.7rem 1rem; color: {INK};
  font-size: 0.92rem; margin: 0.4rem 0 1rem 0; }}
.ls-track {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 0; margin: 0.6rem 0 1.6rem 0; }}
.ls-stage {{ position: relative; padding: 1.1rem 0.8rem 0.4rem 0; }}
.ls-stage::before {{ content: ""; position: absolute; top: 0.45rem; left: 0; right: 0; height: 3px; background: {RULE}; }}
.ls-stage .bar {{ position: absolute; top: 0.45rem; left: 0; height: 3px; background: {TEAL}; }}
.ls-stage .dot {{ position: absolute; top: 0.12rem; left: 0; width: 0.75rem; height: 0.75rem; border-radius: 50%;
  background: {PAPER}; border: 3px solid {TEAL}; }}
.ls-stage .n {{ font-size: 2.1rem; font-weight: 700; color: {INK}; line-height: 1.1; margin-top: 0.5rem; }}
.ls-stage .of {{ font-size: 0.95rem; color: {MUTED}; font-weight: 500; }}
.ls-stage .label {{ font-weight: 600; color: {INK}; }}
.ls-stage .sub {{ color: {MUTED}; font-size: 0.82rem; }}
.ls-kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 1rem; margin: 0.2rem 0 1.2rem 0; }}
.ls-kpi {{ border-left: 3px solid {TEAL}; padding: 0.15rem 0 0.15rem 0.9rem; }}
.ls-kpi .k-label {{ color: {MUTED}; font-size: 0.85rem; }}
.ls-kpi .k-value {{ color: {INK}; font-size: 2rem; font-weight: 700; line-height: 1.2; letter-spacing: -0.01em; }}
.ls-kpi .k-sub {{ color: {MUTED}; font-size: 0.82rem; }}
.ls-rec {{ border-top: 1px solid {RULE}; padding: 0.7rem 0; }}
.ls-rec b {{ color: {INK}; }}
.ls-rec span {{ color: {MUTED}; font-size: 0.9rem; }}
section[data-testid="stSidebar"] {{ border-right: 1px solid {RULE}; }}
@media (max-width: 760px) {{ .ls-track {{ grid-template-columns: repeat(2, 1fr); row-gap: 0.6rem; }} }}
@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; animation: none !important; }} }}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def header(title: str, lede: str) -> None:
    st.title(title)
    st.markdown(f'<p class="ls-lede">{html.escape(lede)}</p>', unsafe_allow_html=True)


def pill(text: str) -> str:
    color = STATUS_COLOR.get(str(text).upper(), MUTED)
    return f'<span class="ls-pill" style="color:{color}">{html.escape(str(text))}</span>'


def note(text: str) -> None:
    st.markdown(f'<div class="ls-note">{html.escape(text)}</div>', unsafe_allow_html=True)


def color_status(df: pd.DataFrame, *cols: str):
    """Pandas Styler colouring status-like columns by meaning."""
    def paint(v):
        c = STATUS_COLOR.get(str(v).upper())
        return f"color: {c}; font-weight: 600" if c else ""
    styler = df.style
    for col in cols:
        if col in df.columns:
            styler = styler.map(paint, subset=[col])
    return styler


def style_fig(fig: go.Figure, height: int = 320) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=8, r=8, t=36, b=8), paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)", font=dict(family="Public Sans, Helvetica, Arial, sans-serif", color=INK, size=13),
        legend=dict(orientation="h", yanchor="top", y=-0.2, x=0, title=None, traceorder="normal"),
        title=dict(font=dict(size=15)),
    )
    fig.update_xaxes(gridcolor=RULE, zerolinecolor=RULE)
    fig.update_yaxes(gridcolor=RULE, zerolinecolor=RULE)
    return fig


def kpis(items: list[tuple]) -> None:
    """Row of KPI blocks: (label, value[, sub-text[, colour]])."""
    cells = []
    for item in items:
        label, value, sub, color = (list(item) + ["", None])[:4]
        border = f' style="border-left-color:{color}"' if color else ""
        cells.append(f'<div class="ls-kpi"{border}><div class="k-label">{html.escape(str(label))}</div>'
                     f'<div class="k-value">{html.escape(str(value))}</div>'
                     f'<div class="k-sub">{html.escape(str(sub))}</div></div>')
    st.markdown(f'<div class="ls-kpis">{"".join(cells)}</div>', unsafe_allow_html=True)


def lifecycle_track(m: dict) -> None:
    total = max(m["total"], 1)
    stages = [("Discovered", m["total"], "objects found"), ("Assessed", m["assessed"], "scored"),
              ("Converted", m["converted"], "DDL or SQL ready"), ("Migrated", m["migrated"], "data loaded"),
              ("Validated", m["validated"], "all checks passed")]
    cells = []
    for label, n, sub in stages:
        pct = 100 * n / total
        cells.append(f'<div class="ls-stage"><div class="bar" style="width:{pct:.0f}%"></div><div class="dot"></div>'
                     f'<div class="n">{n}<span class="of"> / {m["total"]}</span></div>'
                     f'<div class="label">{label}</div><div class="sub">{sub}</div></div>')
    st.markdown(f'<div class="ls-track" role="list" aria-label="Migration lifecycle">{"".join(cells)}</div>',
                unsafe_allow_html=True)


def dependency_graph(nodes: pd.DataFrame, edges: list[tuple[str, str]], title: str) -> go.Figure:
    """Layered graph. nodes: object_id, layer, label, color, hover."""
    pos = {}
    for layer, grp in nodes.groupby("layer"):
        for i, oid in enumerate(sorted(grp["object_id"])):
            pos[oid] = (layer, -i)
    fig = go.Figure()
    for a, b in edges:
        if a in pos and b in pos:
            (x0, y0), (x1, y1) = pos[b], pos[a]
            fig.add_annotation(x=x1, y=y1, ax=x0, ay=y0, xref="x", yref="y", axref="x", ayref="y",
                               showarrow=True, arrowhead=2, arrowsize=1, arrowwidth=1, arrowcolor=RULE,
                               standoff=8, startstandoff=8)
    fig.add_trace(go.Scatter(
        x=[pos[o][0] for o in nodes["object_id"]], y=[pos[o][1] for o in nodes["object_id"]],
        mode="markers+text", text=nodes["label"], textposition="middle right",
        marker=dict(size=13, color=nodes["color"], line=dict(width=1.5, color="white")),
        hovertext=nodes["hover"], hoverinfo="text", showlegend=False))
    layers = sorted(nodes["layer"].unique())
    fig.update_xaxes(tickvals=layers, ticktext=[f"Wave {int(w)}" for w in layers], range=[min(layers) - 0.2, max(layers) + 0.9])
    fig.update_yaxes(visible=False)
    return style_fig(fig, height=max(360, 34 * nodes.groupby("layer").size().max() + 80)).update_layout(title=title)
