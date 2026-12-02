"""Pipeline execution for the UI.

The default simulation run is computed once per process and shared (it is
deterministic). Runs with custom options (clean data, live connections) are
computed per session in an isolated working directory so concurrent users of a
deployed app never touch each other's files.
"""
from __future__ import annotations

import uuid
from dataclasses import replace

import streamlit as st

from accelerator.config import AppSettings, load_settings
from accelerator.pipeline import PipelineResult, run_pipeline
from accelerator.reporting import csv_zip, pdf_report


@st.cache_resource(show_spinner=False)
def _default_run() -> PipelineResult:
    settings = load_settings()
    return run_pipeline(replace(settings, data_dir=settings.data_dir / "shared"))


@st.cache_data(show_spinner=False)
def report_files(_r: PipelineResult, key: str) -> tuple[bytes, bytes]:
    return pdf_report(_r), csv_zip(_r)


def session_settings() -> AppSettings:
    base = st.session_state.get("settings_override") or load_settings()
    if "session_dir" not in st.session_state:
        st.session_state.session_dir = f"session_{uuid.uuid4().hex[:8]}"
    return replace(base, data_dir=load_settings().data_dir / st.session_state.session_dir)


def current_result() -> PipelineResult:
    if "result" in st.session_state:
        return st.session_state.result
    with st.spinner("Running discovery, assessment, conversion, migration and validation…"):
        return _default_run()


def rerun(inject_defects: bool, use_live: bool) -> None:
    settings = replace(session_settings(), inject_demo_defects=inject_defects)
    with st.spinner("Re-running the full pipeline…"):
        st.session_state.result = run_pipeline(settings, prefer_live=use_live)
    st.session_state.run_label = ("Live connections" if use_live else "Simulation") + \
        ("" if inject_defects else " · clean data")


def result_key(r: PipelineResult) -> str:
    return str(id(r))
