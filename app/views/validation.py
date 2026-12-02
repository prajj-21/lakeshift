from __future__ import annotations

import pandas as pd
import streamlit as st
from ui import FAIL, PASS, REVIEW, color_status, header, kpis, note, pill

from accelerator.migration import DEMO_DEFECTS
from accelerator.validation import checks_df, validation_df


def render(r) -> None:
    header("Validation center", "Deterministic source-to-target checks for every loaded table: counts, schema, "
                                "nulls, distincts, aggregates, an order-independent checksum and a keyed record diff.")
    vdf = validation_df(r.validations)
    n = lambda s: int((vdf.status == s).sum()) if len(vdf) else 0  # noqa: E731
    kpis([("Tables validated", len(vdf), f"{len(r.migration) - len(vdf)} not loaded yet"),
          ("Pass", n("PASS"), "every check passed", PASS),
          ("Needs review", n("NEEDS REVIEW"), "difference needs a decision", REVIEW),
          ("Fail", n("FAIL"), "data defect found", FAIL)])
    if r.settings.inject_demo_defects:
        note("Demo scenarios are on: four documented load defects are injected so failures can be shown. "
             "Turn them off under Run options in the sidebar for a clean run.")

    st.subheader("Summary")
    st.dataframe(color_status(vdf, "status"), hide_index=True, width="stretch",
                 column_config={"failure_reasons": st.column_config.TextColumn("Reasons", width="large"),
                                "status": st.column_config.TextColumn("Status", width="medium")})

    if r.validations:
        st.subheader("Table detail")
        names = [v.object_id for v in r.validations]
        default = next((i for i, v in enumerate(r.validations) if v.status.value == "FAIL"), 0)
        pick = st.selectbox("Table", names, index=default)
        v = r.validations[names.index(pick)]
        st.markdown(f"{pill(v.status.value)} &nbsp; **{v.object_id}** → `{v.target}`", unsafe_allow_html=True)
        cdf = pd.DataFrame([{**c.__dict__, "status": c.status.value} for c in v.checks])
        st.dataframe(color_status(cdf, "status"), hide_index=True, width="stretch",
                     column_config={"detail": st.column_config.TextColumn(width="large")})
        if v.examples:
            st.markdown("**Record differences (first examples)**")
            st.dataframe(pd.DataFrame(v.examples), hide_index=True, width="stretch")

    st.subheader("Load log")
    st.dataframe(pd.DataFrame([m.__dict__ for m in r.migration]), hide_index=True, width="stretch")
    with st.expander("Demo defect scenarios"):
        st.dataframe(pd.DataFrame([{"table": d.table, "scenario": d.scenario} for d in DEMO_DEFECTS]),
                     hide_index=True, width="stretch")
    with st.expander("All checks (export)"):
        all_checks = checks_df(r.validations)
        st.dataframe(color_status(all_checks, "status"), hide_index=True, width="stretch")
        st.download_button("Download checks (CSV)", all_checks.to_csv(index=False), file_name="validation_checks.csv")
