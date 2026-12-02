"""Pick a live connector when configured, otherwise fall back to simulation."""
from __future__ import annotations

from ..config import AppSettings
from ..logging_utils import get_logger
from ..models import Platform
from .base import ConnectorError, SourceConnector, TargetConnector
from .simulation import LocalLakehouseTarget, SimulationSourceConnector

log = get_logger("registry")


def source_connector(platform: Platform, settings: AppSettings, prefer_live: bool = False) -> SourceConnector:
    if prefer_live:
        try:
            if platform is Platform.POSTGRES and settings.postgres.configured:
                from .live import PostgresConnector
                return PostgresConnector(settings.postgres)
            if platform is Platform.BIGQUERY and settings.bigquery.configured:
                from .live import BigQueryConnector
                return BigQueryConnector(settings.bigquery)
            if platform is Platform.SNOWFLAKE and settings.snowflake.configured:
                from .live import SnowflakeConnector
                return SnowflakeConnector(settings.snowflake)
        except ConnectorError as exc:
            log.warning("live connector unavailable; using simulation",
                        extra={"platform": platform.value, "reason": str(exc)})
    return SimulationSourceConnector(platform, settings.data_dir, settings.random_seed)


def target_connector(settings: AppSettings, prefer_databricks: bool = False, reset: bool = False) -> TargetConnector:
    if prefer_databricks and settings.databricks.configured:
        from .databricks_target import DatabricksTarget
        return DatabricksTarget(settings.databricks)
    return LocalLakehouseTarget(settings.data_dir, reset=reset)


def live_availability(settings: AppSettings) -> dict[str, bool]:
    return {
        "BigQuery": settings.bigquery.configured,
        "Snowflake": settings.snowflake.configured,
        "PostgreSQL": settings.postgres.configured,
        "Databricks": settings.databricks.configured,
    }
