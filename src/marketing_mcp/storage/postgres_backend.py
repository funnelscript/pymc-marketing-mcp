"""PostgreSQL (Supabase) persistence backend using psycopg v3 with SQLite-compatible repository adapters."""

from __future__ import annotations

import logging
import re
import threading
from typing import Any, cast

import psycopg
from psycopg.rows import DictRow, dict_row

from marketing_mcp.credentials.sqlite_repository import SQLiteCredentialRepository
from marketing_mcp.errors import DomainError
from marketing_mcp.jobs.repository import SQLiteJobRepository
from marketing_mcp.storage.metadata import SQLiteMetadataStore

logger = logging.getLogger(__name__)


class _DualRow(dict[str, Any]):
    """Row supporting both column-name (`row['id']`) and positional (`row[0]`) access."""

    def __init__(self, data: dict[str, Any]):
        super().__init__(data)
        self._values = list(data.values())

    def __getitem__(self, key: str | int) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


class _DummyCursor:
    rowcount = 0

    def fetchone(self):
        return None

    def fetchall(self):
        return []


class _PragmaTableInfoCursor:
    def fetchone(self):
        return (0, "tenant_id", "TEXT", 0, None, 0)

    def fetchall(self):
        return [(0, "tenant_id", "TEXT", 0, None, 0)]


class _PgCursorProxy:
    def __init__(self, cursor: psycopg.Cursor[dict[str, Any]]):
        self._cur = cursor
        self.rowcount = cursor.rowcount

    def fetchone(self) -> _DualRow | None:
        row = self._cur.fetchone()
        return _DualRow(row) if row is not None else None

    def fetchall(self) -> list[_DualRow]:
        return [_DualRow(r) for r in self._cur.fetchall()]


def _translate_sql(sql: str) -> str:
    """Translate SQLite `?` placeholders and `ORDER BY rowid DESC` to PostgreSQL syntax."""
    translated = re.sub(r"\bORDER\s+BY\s+rowid\s+DESC\b", "ORDER BY ctid DESC", sql, flags=re.IGNORECASE)
    out: list[str] = []
    in_single = False
    i = 0
    n = len(translated)
    while i < n:
        ch = translated[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < n and translated[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class _PgConnProxy:
    """Thread-safe psycopg v3 connection wrapper compatible with SQLite repository classes."""

    def __init__(self, dsn: str):
        self._dsn = dsn
        self._lock = threading.RLock()
        self._conn = self._connect()
        self.row_factory: Any = None
        self.in_transaction = False

    def _connect(self) -> psycopg.Connection[DictRow]:
        # prepare_threshold=None disables server-side prepared statements for PgBouncer / Supabase Pooler (port 6543).
        return cast(
            psycopg.Connection[DictRow],
            psycopg.connect(
                self._dsn,
                autocommit=False,
                prepare_threshold=None,
                row_factory=cast(Any, dict_row),
                connect_timeout=10,
            ),
        )

    def _ensure_conn(self) -> psycopg.Connection[DictRow]:
        if self._conn.closed:
            if self.in_transaction:
                raise psycopg.OperationalError("PostgreSQL transaction connection was lost")
            self._conn = self._connect()
        return self._conn

    def execute(self, sql: str, params: Any = ()) -> Any:
        stripped = sql.strip()
        upper = stripped.upper()
        if upper.startswith("PRAGMA TABLE_INFO("):
            return _PragmaTableInfoCursor()
        if upper.startswith("PRAGMA ") or upper in {"BEGIN", "BEGIN IMMEDIATE", "BEGIN EXCLUSIVE", "BEGIN DEFERRED"}:
            return _DummyCursor()

        pg_sql = _translate_sql(sql)
        pg_params = tuple(params) if params else None
        with self._lock:
            try:
                conn = self._ensure_conn()
                if conn.info.transaction_status == psycopg.pq.TransactionStatus.INERROR:
                    raise psycopg.OperationalError("PostgreSQL transaction requires rollback")
                cur = conn.execute(cast(Any, pg_sql), pg_params)
                self.in_transaction = True
                return _PgCursorProxy(cur)
            except (psycopg.OperationalError, psycopg.InterfaceError):
                # A dropped connection may have lost earlier transaction writes.
                # Never retry an individual statement on a replacement connection.
                raise
            except psycopg.Error:
                try:
                    if not self._conn.closed:
                        self._conn.rollback()
                    self.in_transaction = False
                except Exception as rb_exc:
                    logger.debug("Rollback after PostgreSQL error failed: %s", rb_exc)
                raise

    def executescript(self, script: str) -> None:
        with self:
            conn = self._ensure_conn()
            for stmt in script.split(";"):
                s = stmt.strip()
                if s:
                    self.in_transaction = True
                    conn.execute(cast(Any, s))

    def commit(self) -> None:
        with self._lock:
            if self._conn.closed and self.in_transaction:
                raise psycopg.OperationalError("Cannot commit a lost PostgreSQL transaction")
            if not self._conn.closed:
                self._conn.commit()
            self.in_transaction = False

    def rollback(self) -> None:
        with self._lock:
            try:
                if not self._conn.closed:
                    self._conn.rollback()
            except psycopg.Error:
                logger.debug("PostgreSQL rollback failed on closed/errored connection", exc_info=True)
            finally:
                self.in_transaction = False

    def close(self) -> None:
        with self._lock:
            if not self._conn.closed:
                self._conn.close()

    def __enter__(self) -> _PgConnProxy:
        self._lock.acquire()
        return self

    def __exit__(self, exc_type, _exc_val, _exc_tb) -> None:
        try:
            if exc_type is not None:
                self.rollback()
            else:
                self.commit()
        finally:
            self._lock.release()


POSTGRES_SCHEMA_DDL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS datasets (
    dataset_id TEXT PRIMARY KEY,
    tenant_id TEXT,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_datasets_tenant ON datasets(tenant_id);

CREATE TABLE IF NOT EXISTS models (
    model_id TEXT PRIMARY KEY,
    tenant_id TEXT,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_models_tenant ON models(tenant_id);

CREATE TABLE IF NOT EXISTS scenarios (
    scenario_id TEXT PRIMARY KEY,
    model_id TEXT,
    tenant_id TEXT,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_scenarios_tenant ON scenarios(tenant_id);

CREATE TABLE IF NOT EXISTS clv_models (
    model_id TEXT PRIMARY KEY,
    tenant_id TEXT,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_clv_models_tenant ON clv_models(tenant_id);

CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL,
    status TEXT NOT NULL,
    owner TEXT NOT NULL DEFAULT 'local',
    tenant_id TEXT,
    idempotency_key TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    payload TEXT NOT NULL,
    result TEXT,
    error TEXT,
    lease_owner TEXT,
    lease_expires_at TEXT,
    fence_token INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_idempotency ON jobs(idempotency_key);
CREATE INDEX IF NOT EXISTS idx_jobs_tenant ON jobs(tenant_id);
CREATE INDEX IF NOT EXISTS idx_jobs_lease ON jobs(status, lease_expires_at);

CREATE TABLE IF NOT EXISTS job_checkpoints (
    checkpoint_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
    stage TEXT NOT NULL,
    step INTEGER NOT NULL DEFAULT 0,
    total_steps INTEGER NOT NULL DEFAULT 1,
    progress_percent DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    state_data TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_checkpoints_job ON job_checkpoints(job_id, created_at);

CREATE TABLE IF NOT EXISTS artifact_lifecycle (
    artifact_uri TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    size_bytes BIGINT NOT NULL,
    sha256 TEXT NOT NULL,
    exported_at TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_artifact_lifecycle_status ON artifact_lifecycle(status, expires_at);

CREATE TABLE IF NOT EXISTS agent_insights (
    insight_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    category TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'info',
    summary TEXT NOT NULL,
    details TEXT,
    model_id TEXT,
    dataset_id TEXT,
    tags TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_insights_tenant ON agent_insights(tenant_id);

CREATE TABLE IF NOT EXISTS organization_mapping_profiles (
    profile_id TEXT PRIMARY KEY,
    organization_id TEXT NOT NULL,
    profile_name TEXT NOT NULL,
    mappings TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mapping_profiles_org ON organization_mapping_profiles(organization_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_mapping_profiles_org_name ON organization_mapping_profiles(organization_id, profile_name);

CREATE TABLE IF NOT EXISTS experiments (
    experiment_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    channel TEXT NOT NULL,
    archived INTEGER NOT NULL DEFAULT 0,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_experiments_tenant ON experiments(tenant_id);
CREATE INDEX IF NOT EXISTS idx_experiments_channel ON experiments(channel);

CREATE TABLE IF NOT EXISTS credentials (
    credential_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    owner_subject TEXT NOT NULL,
    name TEXT NOT NULL,
    prefix TEXT NOT NULL,
    verifier TEXT NOT NULL,
    scopes TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    revoked_at TEXT,
    last_used_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_credentials_prefix ON credentials(prefix);
CREATE INDEX IF NOT EXISTS idx_credentials_owner ON credentials(tenant_id, owner_subject);

CREATE TABLE IF NOT EXISTS credential_audit_events (
    event_id TEXT PRIMARY KEY,
    credential_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    actor_subject TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_credential_audit_tenant ON credential_audit_events(tenant_id, created_at DESC);

CREATE TABLE IF NOT EXISTS members (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'member',
    tenant_id TEXT NOT NULL,
    suspended INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_members_email ON members(email);
CREATE INDEX IF NOT EXISTS idx_members_tenant ON members(tenant_id);

CREATE TABLE IF NOT EXISTS activation_codes (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    label TEXT,
    max_calls INTEGER NOT NULL DEFAULT 50,
    used_calls INTEGER NOT NULL DEFAULT 0,
    call_cost INTEGER NOT NULL DEFAULT 1,
    suspended INTEGER NOT NULL DEFAULT 0,
    is_used INTEGER NOT NULL DEFAULT 0,
    account_id TEXT,
    created_at TEXT NOT NULL,
    activated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_activation_codes_code ON activation_codes(code);
CREATE INDEX IF NOT EXISTS idx_activation_codes_account ON activation_codes(account_id);

CREATE TABLE IF NOT EXISTS admin_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    global_call_cost INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tool_usage_logs (
    id TEXT PRIMARY KEY,
    member_id TEXT,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    tool_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'success',
    duration_ms DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    credits_charged INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tool_usage_member ON tool_usage_logs(member_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tool_usage_tool ON tool_usage_logs(tool_name);
"""


def ensure_postgres_schema(conn: _PgConnProxy) -> None:
    """Idempotently create all tables and record the baseline schema version."""
    conn.executescript(POSTGRES_SCHEMA_DDL)
    with conn:
        conn.execute(
            """
            INSERT INTO schema_migrations (version, name, applied_at)
            VALUES (?, ?, ?)
            ON CONFLICT (version) DO NOTHING
            """,
            (9, "postgres_baseline_schema", "2026-12-02T00:00:00+00:00"),
        )


class PostgresJobRepository(SQLiteJobRepository):
    """Use PostgreSQL row locks for claims and state transitions."""

    _claim_selection_suffix = " FOR UPDATE SKIP LOCKED"
    _transition_selection_suffix = " FOR UPDATE"
    _recovery_selection_suffix = " FOR UPDATE SKIP LOCKED"


class PostgresPersistenceBackend:
    """Shared PostgreSQL persistence backend for multi-instance Cloud Run & Supabase."""

    def __init__(self, shared_sql_url: str):
        conn = None
        try:
            conn = _PgConnProxy(shared_sql_url)
            ensure_postgres_schema(conn)
            self.metadata = SQLiteMetadataStore(cast(Any, conn))
            self.jobs = PostgresJobRepository(cast(Any, conn), lock=conn._lock)
            self.credentials = SQLiteCredentialRepository(conn)
        except (psycopg.OperationalError, psycopg.InterfaceError):
            if conn is not None:
                conn.close()
            raise DomainError(
                "DEPENDENCY_UNAVAILABLE",
                "PostgreSQL persistence is unavailable.",
                next_action="Verify database connectivity and server configuration.",
            ) from None
        self._conn = conn

    def probe(self) -> None:
        row = self._conn.execute("SELECT MAX(version) AS max_v FROM schema_migrations").fetchone()
        if row is None or row[0] is None:
            raise DomainError("DEPENDENCY_UNAVAILABLE", "PostgreSQL persistence schema is unavailable")

    def close(self) -> None:
        self._conn.close()


__all__ = ["PostgresPersistenceBackend", "ensure_postgres_schema"]
