from __future__ import annotations

from dataclasses import replace

import pandas as pd
import plotly.express as px
import streamlit as st
from ui import FAIL, MUTED, PASS, REVIEW, TEAL, color_status, dependency_graph, header, note, style_fig

from accelerator.config import BigQuerySettings, PostgresSettings, Secret, SnowflakeSettings, load_settings
from accelerator.connectors.base import ConnectorError
from accelerator.connectors.registry import live_availability

COMPLEXITY_COLOR = {"LOW": PASS, "MEDIUM": REVIEW, "HIGH": FAIL}


def _connections() -> None:
    st.markdown("Connect a real source, or keep the built-in sample estates. Secrets are held only in this "
                "browser session, are masked on screen and are never written to logs.")
    avail = live_availability(load_settings())
    st.caption("Configured through environment variables: " +
               ", ".join(f"{k} {'✓' if v else '—'}" for k, v in avail.items()))
    base = st.session_state.get("settings_override") or load_settings()
    kind = st.radio("Source platform", ["PostgreSQL", "BigQuery", "Snowflake", "CSV/SQL simulation"],
                    horizontal=True)
    if kind == "CSV/SQL simulation":
        st.success("Simulation mode is active by default: three seeded sample estates (BigQuery retail, "
                   "Snowflake finance, PostgreSQL CRM) and 18 SQL scripts with real incompatibilities.")
        return
    with st.form(f"conn_{kind}"):
        if kind == "PostgreSQL":
            c1, c2, c3 = st.columns([2, 1, 1])
            host = c1.text_input("Host", base.postgres.host or "localhost")
            port = c2.number_input("Port", value=base.postgres.port, step=1)
            db = c3.text_input("Database", base.postgres.database or "crm")
            c1, c2, c3 = st.columns(3)
            user = c1.text_input("User", base.postgres.user or "")
            pwd = c2.text_input("Password", type="password")
            schema = c3.text_input("Schema", base.postgres.schema)
            new = PostgresSettings(host=host, port=int(port), database=db, user=user,
                                   password=Secret(pwd) if pwd else base.postgres.password, schema=schema)
        elif kind == "BigQuery":
            c1, c2 = st.columns(2)
            project = c1.text_input("Project", base.bigquery.project or "")
            dataset = c2.text_input("Dataset", base.bigquery.dataset or "")
            st.caption("Authentication uses Application Default Credentials or GOOGLE_APPLICATION_CREDENTIALS. "
                       "The BigQuery sandbox works without billing.")
            new = BigQuerySettings(project=project, dataset=dataset, credentials_path=base.bigquery.credentials_path)
        else:
            c1, c2, c3 = st.columns(3)
            account = c1.text_input("Account identifier", base.snowflake.account or "")
            user = c2.text_input("User", base.snowflake.user or "")
            pwd = c3.text_input("Password", type="password")
            c1, c2, c3 = st.columns(3)
            wh = c1.text_input("Warehouse", base.snowflake.warehouse or "")
            db = c2.text_input("Database", base.snowflake.database or "")
            schema = c3.text_input("Schema", base.snowflake.schema)
            new = SnowflakeSettings(account=account, user=user, warehouse=wh, database=db, schema=schema,
                                    password=Secret(pwd) if pwd else base.snowflake.password)
        test, save = st.columns(2)
        do_test = test.form_submit_button("Test connection", width="stretch")
        do_save = save.form_submit_button("Save for this session", type="primary", width="stretch")
    if do_test or do_save:
        field = {"PostgreSQL": "postgres", "BigQuery": "bigquery", "Snowflake": "snowflake"}[kind]
        if do_save:
            st.session_state.settings_override = replace(base, **{field: new})
            st.success("Saved. Turn on “Use live source connections” in the sidebar and re-run the pipeline.")
        if do_test:
            try:
                from accelerator.connectors import live
                cls = {"postgres": live.PostgresConnector, "bigquery": live.BigQueryConnector,
                       "snowflake": live.SnowflakeConnector}[field]
                status = cls(new).test_connection()
                (st.success if status.ok else st.error)(status.message)
            except ConnectorError as exc:
                st.error(str(exc))


def render(r) -> None:
    inv = r.inventory
    header("Source discovery", "A single inventory of databases, tables, columns, statistics and dependencies "
                               "across every connected source.")
    tabs = st.tabs(["Inventory", "Columns & statistics", "Dependencies", "Connections"])

    with tabs[0]:
        conn = pd.DataFrame(inv.connections)
        c = st.columns(4)
        c[0].metric("Sources", len(conn))
        c[1].metric("Tables", len(inv.tables))
        c[2].metric("Columns", sum(len(t.columns) for t in inv.tables))
        c[3].metric("Production size (est.)", f"{sum(t.est_prod_gb for t in inv.tables):,.0f} GB")
        st.subheader("Databases and schemas")
        st.dataframe(inv.databases_df(), hide_index=True, width="stretch",
                     column_config={"est_prod_rows": st.column_config.NumberColumn("Est. prod rows", format="%d"),
                                    "est_prod_gb": st.column_config.NumberColumn("Est. GB", format="%.1f")})
        st.subheader("Tables")
        st.dataframe(inv.tables_df(), hide_index=True, width="stretch",
                     column_config={"est_prod_rows": st.column_config.NumberColumn("Est. prod rows", format="%d"),
                                    "est_prod_gb": st.column_config.NumberColumn("Est. GB", format="%.1f"),
                                    "sample_rows": st.column_config.NumberColumn("Rows profiled", format="%d")})
        st.caption("Rows profiled are the sample loaded locally; estimated production sizes drive sizing risk.")
        st.subheader("Connections used in this run")
        st.dataframe(conn, hide_index=True, width="stretch")

    with tabs[1]:
        cols = inv.columns_df()
        f1, f2 = st.columns([1, 2])
        plat = f1.multiselect("Platform", sorted(cols["platform"].unique()), default=sorted(cols["platform"].unique()))
        table = f2.selectbox("Table", ["All tables"] + sorted(cols["table"].unique()))
        view = cols[cols["platform"].isin(plat)]
        if table != "All tables":
            view = view[view["table"] == table]
        st.dataframe(color_status(view, "type_verdict"), hide_index=True, width="stretch",
                     column_config={"null_pct": st.column_config.ProgressColumn("Null %", min_value=0,
                                                                                max_value=100, format="%.1f%%")})
        verdicts = cols["type_verdict"].value_counts().reindex(["EXACT", "COMPATIBLE", "REVIEW", "MANUAL"]).fillna(0)
        fig = px.bar(x=verdicts.index, y=verdicts.values, color=verdicts.index,
                     color_discrete_map={"EXACT": PASS, "COMPATIBLE": TEAL, "REVIEW": REVIEW, "MANUAL": FAIL})
        fig.update_layout(title="Column type compatibility with Databricks", showlegend=False,
                          xaxis_title=None, yaxis_title="columns")
        st.plotly_chart(style_fig(fig, 280), width="stretch")

    with tabs[2]:
        deps = inv.dependencies_df(r.conversions)
        unresolved = deps[~deps["resolved"]]
        if len(unresolved):
            note(f"{len(unresolved)} reference(s) point to objects that were not discovered: "
                 + ", ".join(sorted(set(unresolved['depends_on']))) + ". These become blockers in the plan.")
        plan = {p.object_id: p for p in r.plan}
        nodes = pd.DataFrame([{"object_id": p.object_id, "layer": p.wave,
                               "label": p.object_id.split(".")[-1].split(":")[-1],
                               "color": COMPLEXITY_COLOR.get(p.complexity, MUTED),
                               "hover": f"{p.object_id}<br>{p.kind} · {p.complexity} · {p.priority}"}
                              for p in plan.values()])
        edges = [(row.object, row.depends_on) for row in deps.itertuples() if row.resolved]
        st.plotly_chart(dependency_graph(nodes, edges, "Dependencies by migration wave (colour = complexity)"),
                        width="stretch")
        st.dataframe(deps, hide_index=True, width="stretch")

    with tabs[3]:
        _connections()
