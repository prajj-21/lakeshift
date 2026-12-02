from __future__ import annotations

from dataclasses import replace

import pytest

from accelerator.config import load_settings


@pytest.fixture()
def settings(tmp_path):
    """Isolated settings: sample estates and target live in a temp dir."""
    base = load_settings()
    return replace(base, data_dir=tmp_path / "data", report_dir=tmp_path / "reports")


@pytest.fixture(scope="session")
def demo_result(tmp_path_factory):
    from accelerator.pipeline import run_pipeline
    base = load_settings()
    d = tmp_path_factory.mktemp("demo")
    return run_pipeline(replace(base, data_dir=d / "data", report_dir=d / "reports", inject_demo_defects=True))


@pytest.fixture(scope="session")
def clean_result(tmp_path_factory):
    from accelerator.pipeline import run_pipeline
    base = load_settings()
    d = tmp_path_factory.mktemp("clean")
    return run_pipeline(replace(base, data_dir=d / "data", report_dir=d / "reports", inject_demo_defects=False))
