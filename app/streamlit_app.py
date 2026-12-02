"""Lakeshift — Cloud-to-Lakehouse Migration Accelerator (Streamlit entry point).

Run locally:      streamlit run app/streamlit_app.py
Databricks App:   see app.yaml at the repository root.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "app"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="Lakeshift · Migration Accelerator", page_icon="🌊", layout="wide")

from state import current_result, rerun  # noqa: E402
from ui import inject_css  # noqa: E402
from views import assessment, converter, dashboard, discovery, planner, reports, validation  # noqa: E402

inject_css()
result = current_result()

with st.sidebar:
    st.markdown("### Lakeshift")
    st.caption("Cloud-to-Lakehouse Migration Accelerator")
    st.markdown(f"**Run:** {st.session_state.get('run_label', 'Simulation · demo scenarios')}  \n"
                f"**Target:** {result.target_name}")
    with st.expander("Run options"):
        defects = st.toggle("Include demo defect scenarios", value=True,
                            help="Four documented load defects so the Validation Center shows real failures.")
        live = st.toggle("Use live source connections", value=False,
                         help="Uses connections configured on Source Discovery; others fall back to samples.")
        if st.button("Re-run pipeline", type="primary", width="stretch"):
            rerun(defects, live)
            st.rerun()

pages = [
    st.Page(lambda: dashboard.render(result), title="Executive Dashboard", icon=":material/dashboard:",
            url_path="dashboard", default=True),
    st.Page(lambda: discovery.render(result), title="Source Discovery", icon=":material/travel_explore:",
            url_path="discovery"),
    st.Page(lambda: assessment.render(result), title="Migration Assessment", icon=":material/fact_check:",
            url_path="assessment"),
    st.Page(lambda: converter.render(result), title="SQL Converter", icon=":material/code:", url_path="converter"),
    st.Page(lambda: planner.render(result), title="Migration Planner", icon=":material/route:", url_path="planner"),
    st.Page(lambda: validation.render(result), title="Validation Center", icon=":material/verified:",
            url_path="validation"),
    st.Page(lambda: reports.render(result), title="Reports & Recommendations", icon=":material/summarize:",
            url_path="reports"),
]
st.navigation(pages).run()
