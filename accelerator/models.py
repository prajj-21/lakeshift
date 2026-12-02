"""Domain models shared by every module."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Platform(str, Enum):
    BIGQUERY = "bigquery"
    SNOWFLAKE = "snowflake"
    POSTGRES = "postgres"

    @property
    def label(self) -> str:
        return {"bigquery": "BigQuery", "snowflake": "Snowflake", "postgres": "PostgreSQL"}[self.value]


class Severity(str, Enum):
    BLOCKER = "BLOCKER"   # cannot be converted automatically; must be redesigned
    MANUAL = "MANUAL"     # needs a hand edit before it will run
    REVIEW = "REVIEW"     # converted, but semantics must be checked
    INFO = "INFO"         # converted; noted for transparency


class Complexity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class CheckStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    NEEDS_REVIEW = "NEEDS REVIEW"


class ObjectStatus(str, Enum):
    DISCOVERED = "DISCOVERED"
    ASSESSED = "ASSESSED"
    CONVERTED = "CONVERTED"
    MIGRATED = "MIGRATED"
    VALIDATED = "VALIDATED"
    FAILED = "FAILED"


@dataclass
class ColumnInfo:
    name: str
    native_type: str
    nullable: bool = True
    is_primary_key: bool = False
    null_count: int | None = None
    distinct_count: int | None = None


@dataclass
class ForeignKey:
    columns: list[str]
    ref_table: str          # fully qualified name of the referenced table
    ref_columns: list[str]


@dataclass
class TableInfo:
    platform: Platform
    database: str
    schema: str
    name: str
    columns: list[ColumnInfo]
    row_count: int = 0
    primary_key: list[str] = field(default_factory=list)
    foreign_keys: list[ForeignKey] = field(default_factory=list)
    est_prod_rows: int = 0
    est_prod_gb: float = 0.0
    storage_table: str | None = None   # physical table name in the simulation store

    @property
    def fqn(self) -> str:
        return f"{self.database}.{self.schema}.{self.name}"

    @property
    def depends_on(self) -> list[str]:
        return sorted({fk.ref_table for fk in self.foreign_keys if fk.ref_table != self.fqn})


@dataclass
class SqlObject:
    platform: Platform
    name: str
    object_type: str        # VIEW | QUERY | PROCEDURE | DDL
    sql: str
    path: str = ""

    @property
    def fqn(self) -> str:
        return f"{self.platform.value}:{self.name}"


@dataclass
class Finding:
    rule_id: str
    severity: Severity
    message: str
    recommendation: str
    auto_fixed: bool = False

    def as_dict(self) -> dict:
        d = asdict(self)
        d["severity"] = self.severity.value
        return d
