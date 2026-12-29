"""Persistence: one relational store per scope (each bank DB, federation DB). Azure SQL in the cloud, SQLite locally."""

from __future__ import annotations

import time
import urllib.parse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, TypeVar

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    create_engine,
    event,
    inspect,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from factory.canonical import utcnow
from factory.config import Settings

T = TypeVar("T")


class UtcDateTime(TypeDecorator[datetime]):
    """Stores naive UTC (portable across SQLite / SQL Server) and always returns aware UTC datetimes."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(UTC).replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _now() -> datetime:
    return utcnow()


# =========================================================== bank scope


class BankBase(DeclarativeBase):
    pass


class Run(BankBase):
    __tablename__ = "runs"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    bank_scope: Mapped[str] = mapped_column(String(32))
    run_type: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24))
    qualification: Mapped[str] = mapped_column(String(16), default="Unknown")
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    kit_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kit_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    profile_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    gateway_build: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_mode: Mapped[str] = mapped_column(String(16), default="agent")
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    harness_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    harness_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    profile_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    baseline_review_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    permit_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    requested_by: Mapped[str] = mapped_column(String(128))
    requested_by_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    request_digest: Mapped[str] = mapped_column(String(64))
    state_version: Mapped[int] = mapped_column(Integer, default=1)
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    correlation_id: Mapped[str] = mapped_column(String(64))
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())


class Step(BankBase):
    __tablename__ = "steps"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    step: Mapped[str] = mapped_column(String(48), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    qualification: Mapped[str] = mapped_column(String(16), default="Unknown")
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    committed_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    artifact_path: Mapped[str | None] = mapped_column(String(256), nullable=True)
    artifact_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class Outbox(BankBase):
    __tablename__ = "outbox"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(96), unique=True)
    topic: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    sent_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(256), nullable=True)


class BankAudit(BankBase):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    actor: Mapped[str] = mapped_column(String(128))
    actor_type: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str] = mapped_column(String(128))
    outcome: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class SimPermitRow(BankBase):
    __tablename__ = "sim_permits"
    permit_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    env_id: Mapped[str] = mapped_column(String(64))
    fault_types: Mapped[list[str]] = mapped_column(JSON)
    max_intensity: Mapped[float] = mapped_column(Float)
    max_duration_s: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())
    approved_by: Mapped[str] = mapped_column(String(128))
    approved_by_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)


class DrillEnv(BankBase):
    __tablename__ = "drill_envs"
    env_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dirty: Mapped[bool] = mapped_column(Boolean, default=False)
    last_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_cleanup_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    last_cleanup_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class EvidencePackageRow(BankBase):
    __tablename__ = "evidence_packages"
    package_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    manifest_path: Mapped[str] = mapped_column(String(256))
    manifest_sha256: Mapped[str] = mapped_column(String(64))
    kid: Mapped[str | None] = mapped_column(String(256), nullable=True)
    supersedes: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    review_status: Mapped[str] = mapped_column(String(16), default="Pending")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)


class ReviewRow(BankBase):
    __tablename__ = "reviews"
    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    package_id: Mapped[str] = mapped_column(String(64))
    reviewer: Mapped[str] = mapped_column(String(128))
    reviewer_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    decision: Mapped[str] = mapped_column(String(16))
    reasons: Mapped[str] = mapped_column(Text)
    verification: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)


class CatalogReviewRow(BankBase):
    __tablename__ = "catalog_reviews"
    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(16))
    reviewer: Mapped[str] = mapped_column(String(128))
    reasons: Mapped[str] = mapped_column(Text)
    catalog_sha256: Mapped[str] = mapped_column(String(64))
    artifact_path: Mapped[str] = mapped_column(String(256))
    artifact_sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    __table_args__ = (UniqueConstraint("run_id", "version"),)


class ReceiptIssued(BankBase):
    __tablename__ = "receipts_issued"
    receipt_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    package_id: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    send_status: Mapped[str] = mapped_column(String(16), default="Pending")
    issued_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class ExportLog(BankBase):
    __tablename__ = "export_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    kind: Mapped[str] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(16))
    reasons: Mapped[list[str]] = mapped_column(JSON)
    population_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    population_size: Mapped[int | None] = mapped_column(Integer, nullable=True)


class WaveLocalState(BankBase):
    __tablename__ = "wave_local"
    wave_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    snapshot_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(24))
    seq: Mapped[int] = mapped_column(Integer, default=0)
    injected: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)


# =========================================================== federation scope


class FedBase(DeclarativeBase):
    pass


class ReceiptRow(FedBase):
    __tablename__ = "receipts"
    receipt_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    participant_id: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    kid: Mapped[str] = mapped_column(String(256))
    signature: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class MetricWindowRow(FedBase):
    __tablename__ = "metric_windows"
    event_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    participant_id: Mapped[str] = mapped_column(String(32))
    seq: Mapped[int] = mapped_column(Integer)
    window_start: Mapped[datetime] = mapped_column(UtcDateTime())
    window_end: Mapped[datetime] = mapped_column(UtcDateTime())
    event_time: Mapped[datetime] = mapped_column(UtcDateTime())
    collected_time: Mapped[datetime] = mapped_column(UtcDateTime())
    received_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    processed: Mapped[bool] = mapped_column(Boolean, default=False)


class Heartbeat(FedBase):
    __tablename__ = "heartbeats"
    participant_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_event_time: Mapped[datetime] = mapped_column(UtcDateTime())
    last_received_at: Mapped[datetime] = mapped_column(UtcDateTime())
    last_seq: Mapped[int] = mapped_column(Integer, default=0)


class WaveRow(FedBase):
    __tablename__ = "waves"
    wave_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(24), default="Planning")
    state_version: Mapped[int] = mapped_column(Integer, default=1)
    current_snapshot_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    irreversible_point_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)


class SnapshotRow(FedBase):
    __tablename__ = "snapshots"
    snapshot_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    wave_id: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer)
    digest: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="Open")
    status_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())
    __table_args__ = (UniqueConstraint("wave_id", "version"),)


class DecisionRow(FedBase):
    __tablename__ = "decisions"
    decision_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(String(64))
    snapshot_version: Mapped[int] = mapped_column(Integer)
    approver_id: Mapped[str] = mapped_column(String(128))
    approver_name: Mapped[str] = mapped_column(String(256))
    outcome: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(Text)
    valid: Mapped[bool] = mapped_column(Boolean, default=True)
    invalidated_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)


class AlertRow(FedBase):
    __tablename__ = "alerts"
    alert_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    rule_id: Mapped[str] = mapped_column(String(32))
    target: Mapped[str] = mapped_column(String(64))
    window_key: Mapped[str] = mapped_column(String(64))
    severity: Mapped[str] = mapped_column(String(16))
    facts: Mapped[dict[str, Any]] = mapped_column(JSON)
    rule_version: Mapped[str] = mapped_column(String(16))
    event_time: Mapped[datetime] = mapped_column(UtcDateTime())
    condition_met_at: Mapped[datetime] = mapped_column(UtcDateTime())
    recorded_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    status: Mapped[str] = mapped_column(String(16), default="Open")
    recommendation: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation_status: Mapped[str] = mapped_column(String(16), default="Pending")
    __table_args__ = (UniqueConstraint("rule_id", "target", "window_key"),)


class MonitorDecisionRow(FedBase):
    __tablename__ = "monitor_decisions"
    decision_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    alert_id: Mapped[str] = mapped_column(String(64))
    decided_by: Mapped[str] = mapped_column(String(128))
    decided_by_name: Mapped[str] = mapped_column(String(256))
    option: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)


class NotificationRow(FedBase):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[str] = mapped_column(String(64), unique=True)
    channel: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="Pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)


class FedAudit(FedBase):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)
    actor: Mapped[str] = mapped_column(String(128))
    actor_type: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str] = mapped_column(String(128))
    outcome: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class MonitorState(FedBase):
    __tablename__ = "monitor_state"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_now)


# =========================================================== engines


def database_url(settings: Settings, scope: str) -> str:
    if settings.database_url:
        return settings.database_url
    if settings.database_url_template:
        return settings.database_url_template.format(scope=scope.replace("-", "_"))
    if settings.is_azure and settings.sql_server_fqdn:
        odbc = (
            "Driver={ODBC Driver 18 for SQL Server};"
            f"Server=tcp:{settings.sql_server_fqdn},1433;Database={settings.sql_database};"
            "Encrypt=yes;TrustServerCertificate=no;Connection Timeout=60;"
            f"Authentication=ActiveDirectoryMsi;UID={settings.azure_client_id}"
        )
        return "mssql+pyodbc:///?odbc_connect=" + urllib.parse.quote_plus(odbc)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{settings.data_dir / (scope + '.db')}"


class Database:
    def __init__(self, url: str, base: type[DeclarativeBase]) -> None:
        kwargs: dict[str, Any] = {"pool_pre_ping": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        else:
            kwargs.update(pool_size=5, max_overflow=5, pool_recycle=1800)
        self.engine: Engine = create_engine(url, **kwargs)
        if url.startswith("sqlite"):

            @event.listens_for(self.engine, "connect")
            def _pragma(dbapi_conn: Any, _: Any) -> None:
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA busy_timeout=30000")
                cur.close()

        self.base = base
        self._session = sessionmaker(self.engine, expire_on_commit=False)

    def create_all(self) -> None:
        with_retry(lambda: self.base.metadata.create_all(self.engine))
        if self.base is BankBase:
            self._harness_columns()

    def _harness_columns(self) -> None:
        """Add nullable provenance columns without inventing snapshots for pre-migration runs."""
        with self.engine.begin() as connection:
            if connection.dialect.name == "sqlite":
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            elif connection.dialect.name == "mssql":
                # NOCOUNT is session state: restore it so pooled connections still report UPDATE row counts.
                try:
                    acquired = connection.exec_driver_sql(
                        "SET NOCOUNT ON; DECLARE @result int; "
                        "EXEC @result = sys.sp_getapplock @Resource='factory.harness-schema.v1', "
                        "@LockMode='Exclusive', @LockOwner='Transaction', @LockTimeout=30000; SELECT @result"
                    ).scalar_one()
                finally:
                    connection.exec_driver_sql("SET NOCOUNT OFF")
                if acquired < 0:
                    raise RuntimeError("could not acquire the harness schema migration lock")
            for model, names in ((Run, ("harness_sha256", "harness_snapshot", "profile_snapshot", "baseline_review_id")), (EvidencePackageRow, ("request_digest",))):
                existing = {column["name"] for column in inspect(connection).get_columns(model.__tablename__)}
                for name in names:
                    if name not in existing:
                        column = model.__table__.c[name]
                        sql_type = column.type.compile(dialect=self.engine.dialect)
                        connection.exec_driver_sql(f"ALTER TABLE {model.__tablename__} ADD {name} {sql_type} NULL")

    @contextmanager
    def session(self) -> Iterator[Session]:
        s = self._session()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()


def with_retry[T](fn: Callable[[], T], attempts: int = 6, base_delay: float = 2.0) -> T:
    """Retries transient connection errors (e.g. Azure SQL cold start)."""
    transient_markers = ("40613", "40501", "40197", "49918", "10928", "10929", "HYT00", "08S01", "08001", "locked")
    for i in range(attempts):
        try:
            return fn()
        except (OperationalError, DBAPIError) as exc:
            transient = isinstance(exc, OperationalError) or any(m in str(exc) for m in transient_markers)
            if i == attempts - 1 or not transient:
                raise
            time.sleep(base_delay * (i + 1))
    raise RuntimeError("unreachable")
