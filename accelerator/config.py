"""Configuration loaded exclusively from environment variables.

No secrets are ever hard-coded. Secret values are wrapped in ``Secret`` so that
accidental ``print``/``repr``/logging shows a mask instead of the value.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


class Secret:
    """Holds a sensitive string; never renders its value."""

    __slots__ = ("_value",)

    def __init__(self, value: str | None):
        self._value = value or ""

    def reveal(self) -> str:
        return self._value

    def is_set(self) -> bool:
        return bool(self._value)

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return "Secret(********)" if self._value else "Secret(<unset>)"

    __str__ = __repr__


def _env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return value if value not in (None, "") else default


@dataclass(frozen=True)
class PostgresSettings:
    host: str | None = field(default_factory=lambda: _env("LS_PG_HOST"))
    port: int = field(default_factory=lambda: int(_env("LS_PG_PORT", "5432")))
    database: str | None = field(default_factory=lambda: _env("LS_PG_DATABASE"))
    user: str | None = field(default_factory=lambda: _env("LS_PG_USER"))
    password: Secret = field(default_factory=lambda: Secret(_env("LS_PG_PASSWORD")))
    schema: str = field(default_factory=lambda: _env("LS_PG_SCHEMA", "public"))

    @property
    def configured(self) -> bool:
        return bool(self.host and self.database and self.user)


@dataclass(frozen=True)
class BigQuerySettings:
    project: str | None = field(default_factory=lambda: _env("LS_BQ_PROJECT"))
    dataset: str | None = field(default_factory=lambda: _env("LS_BQ_DATASET"))
    credentials_path: str | None = field(default_factory=lambda: _env("GOOGLE_APPLICATION_CREDENTIALS"))

    @property
    def configured(self) -> bool:
        return bool(self.project and self.dataset)


@dataclass(frozen=True)
class SnowflakeSettings:
    account: str | None = field(default_factory=lambda: _env("LS_SF_ACCOUNT"))
    user: str | None = field(default_factory=lambda: _env("LS_SF_USER"))
    password: Secret = field(default_factory=lambda: Secret(_env("LS_SF_PASSWORD")))
    warehouse: str | None = field(default_factory=lambda: _env("LS_SF_WAREHOUSE"))
    database: str | None = field(default_factory=lambda: _env("LS_SF_DATABASE"))
    schema: str = field(default_factory=lambda: _env("LS_SF_SCHEMA", "PUBLIC"))

    @property
    def configured(self) -> bool:
        return bool(self.account and self.user and self.password.is_set() and self.database)


@dataclass(frozen=True)
class DatabricksSettings:
    server_hostname: str | None = field(default_factory=lambda: _env("DATABRICKS_SERVER_HOSTNAME"))
    http_path: str | None = field(default_factory=lambda: _env("DATABRICKS_HTTP_PATH"))
    token: Secret = field(default_factory=lambda: Secret(_env("DATABRICKS_TOKEN")))
    catalog: str = field(default_factory=lambda: _env("DATABRICKS_CATALOG", "workspace"))
    schema: str = field(default_factory=lambda: _env("DATABRICKS_SCHEMA", "migration_target"))

    @property
    def configured(self) -> bool:
        return bool(self.server_hostname and self.http_path and self.token.is_set())


@dataclass(frozen=True)
class AppSettings:
    data_dir: Path = field(default_factory=lambda: Path(_env("LS_DATA_DIR", str(REPO_ROOT / "data"))))
    sql_dir: Path = field(default_factory=lambda: Path(_env("LS_SQL_DIR", str(REPO_ROOT / "sample_sql"))))
    report_dir: Path = field(default_factory=lambda: Path(_env("LS_REPORT_DIR", str(REPO_ROOT / "reports"))))
    log_level: str = field(default_factory=lambda: _env("LS_LOG_LEVEL", "INFO"))
    random_seed: int = field(default_factory=lambda: int(_env("LS_RANDOM_SEED", "42")))
    # Demo-only: inject deterministic defects into the simulated target so the
    # validation centre can show realistic FAIL / NEEDS REVIEW results.
    inject_demo_defects: bool = field(
        default_factory=lambda: _env("LS_INJECT_DEMO_DEFECTS", "true").lower() == "true"
    )
    postgres: PostgresSettings = field(default_factory=PostgresSettings)
    bigquery: BigQuerySettings = field(default_factory=BigQuerySettings)
    snowflake: SnowflakeSettings = field(default_factory=SnowflakeSettings)
    databricks: DatabricksSettings = field(default_factory=DatabricksSettings)

    def ensure_dirs(self) -> "AppSettings":
        """Create working dirs; fall back to the temp dir when the checkout is read-only."""
        import tempfile
        updates = {}
        for attr in ("data_dir", "report_dir"):
            d: Path = getattr(self, attr)
            try:
                d.mkdir(parents=True, exist_ok=True)
                probe = d / ".write_probe"
                probe.write_text("ok")
                probe.unlink()
            except OSError:
                fallback = Path(tempfile.gettempdir()) / "lakeshift" / d.name
                fallback.mkdir(parents=True, exist_ok=True)
                updates[attr] = fallback
        if updates:
            from dataclasses import replace
            return replace(self, **updates)
        return self


def load_settings() -> AppSettings:
    return AppSettings().ensure_dirs()
