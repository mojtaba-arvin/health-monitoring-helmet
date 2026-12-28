"""SQLite WAL storage for minimized operational events with bounded replay metadata."""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import time
from api.cursors import CursorExpiredError
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from observability.tracing import extract_trace_context


class GatewayError(ValueError):
    """A rejected gateway operation."""


class QueueFullError(GatewayError):
    """Bounded delivery capacity is exhausted; the event was not accepted."""


@dataclass(frozen=True)
class DeliveryPolicy:
    """Explicit deployment/test parameters; no product capacity is invented."""

    max_events: int
    max_bytes: int
    reserved_priority_events: int
    reserved_priority_bytes: int
    batch_max_events: int
    retry_base_seconds: float
    retry_max_seconds: float
    jitter_ratio: float

    def __post_init__(self) -> None:
        integer_values = (
            self.max_events, self.max_bytes, self.reserved_priority_events,
            self.reserved_priority_bytes, self.batch_max_events,
        )
        if any(type(value) is not int or value <= 0 for value in integer_values):
            raise GatewayError("delivery count, byte, reserve, and batch limits must be positive integers")
        if self.reserved_priority_events >= self.max_events or self.reserved_priority_bytes >= self.max_bytes:
            raise GatewayError("priority reserve must be smaller than total queue capacity")
        if self.batch_max_events > self.max_events:
            raise GatewayError("delivery batch limit cannot exceed total queue event capacity")
        if (
            not math.isfinite(self.retry_base_seconds) or not math.isfinite(self.retry_max_seconds)
            or self.retry_base_seconds <= 0 or self.retry_max_seconds < self.retry_base_seconds
        ):
            raise GatewayError("retry base and cap must be finite, positive, and ordered")
        if not math.isfinite(self.jitter_ratio) or not 0 <= self.jitter_ratio < 1:
            raise GatewayError("jitter ratio must be finite and in [0, 1)")


class ConflictError(GatewayError):
    """An event identity or sequence conflicts with committed state."""


class DeviceDeletedError(GatewayError):
    """A deletion tombstone blocks recreation of a device scope."""


@dataclass(frozen=True)
class Event:
    """An allow-listed status event; raw sensor payloads are not representable."""

    event_id: str
    device_id: str
    sequence: int
    device_timestamp_ms: int
    state: str
    fault_code: str | None
    source_class: str
    human_data: bool
    fall_confirmation: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        payload = {
            "event_id": self.event_id,
            "device_id": self.device_id,
            "sequence": self.sequence,
            "device_timestamp_ms": self.device_timestamp_ms,
            "state": self.state,
            "fault_code": self.fault_code,
            "source_class": self.source_class,
            "human_data": self.human_data,
        }
        # Omit the optional extension when absent to preserve legacy canonical JSON.
        if self.fall_confirmation is not None:
            payload["fall_confirmation"] = self.fall_confirmation
        return payload


class SQLiteStore:
    """Durable event store with explicit event and tombstone retention lifetimes."""

    SCHEMA_VERSION = 14

    def __init__(
        self,
        path: str | Path,
        *,
        retention_seconds: int,
        tombstone_retention_seconds: int,
        clock=time.time,
        delivery_policy: DeliveryPolicy | None = None,
        audit_retention_seconds: int | None = None,
    ) -> None:
        if type(retention_seconds) is not int or retention_seconds <= 0:
            raise GatewayError("a positive finite operational-metadata retention TTL is required")
        if type(tombstone_retention_seconds) is not int or tombstone_retention_seconds <= 0:
            raise GatewayError("a positive finite tombstone retention TTL is required")
        if tombstone_retention_seconds < retention_seconds:
            raise GatewayError("tombstone retention must be at least event retention")
        if audit_retention_seconds is None:
            audit_retention_seconds = retention_seconds
        if type(audit_retention_seconds) is not int or audit_retention_seconds <= 0:
            raise GatewayError("audit retention must be explicitly positive")
        self.path = str(path)
        self.retention_seconds = retention_seconds
        self.tombstone_retention_seconds = tombstone_retention_seconds
        self.audit_retention_seconds = audit_retention_seconds
        self._clock = clock
        self.delivery_policy = delivery_policy
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA secure_delete=ON")
        return db

    def _initialize(self) -> None:
        with closing(self._connect()) as db:
            mode = db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise GatewayError("SQLite refused WAL journal mode")
            version = int(db.execute("PRAGMA user_version").fetchone()[0])
            tables = {
                row[0] for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if version == 0 and "events" in tables:
                legacy = {"events", "device_cursors", "deletion_ledger", "audit"} & tables
                nonempty = []
                for table in sorted(legacy):
                    count = int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                    if count:
                        nonempty.append(table)
                if nonempty:
                    raise GatewayError(
                        "legacy gateway database contains records without stable event identity "
                        "and explicit source classification; export and reconcile it before migration"
                    )
                for table in sorted(legacy):
                    db.execute(f"DROP TABLE {table}")
            elif version not in {0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, self.SCHEMA_VERSION}:
                raise GatewayError(f"unsupported gateway database schema version: {version}")

            db.executescript("""
                CREATE TABLE IF NOT EXISTS rate_limit_windows (
                    scope_key TEXT NOT NULL,
                    subject_key TEXT NOT NULL,
                    window_start INTEGER NOT NULL,
                    request_count INTEGER NOT NULL CHECK(request_count > 0),
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (scope_key, subject_key, window_start)
                );
                CREATE INDEX IF NOT EXISTS rate_limit_windows_window
                    ON rate_limit_windows(window_start);
                CREATE TABLE IF NOT EXISTS api_idempotency (
                    tenant_id TEXT NOT NULL,
                    subject_id TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    key_hash TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending', 'completed')),
                    response_json TEXT,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, subject_id, operation, key_hash)
                );
                CREATE INDEX IF NOT EXISTS api_idempotency_expiry
                    ON api_idempotency(expires_at);
                CREATE TABLE IF NOT EXISTS event_replay_watermarks (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    max_deleted_sequence INTEGER NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, device_id)
                );
                CREATE TABLE IF NOT EXISTS sensor_replay_watermarks (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    boot_id TEXT NOT NULL,
                    max_deleted_sequence INTEGER NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, device_id, boot_id)
                );
                CREATE TABLE IF NOT EXISTS device_cursors (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    last_sequence INTEGER NOT NULL,
                    last_event_id TEXT NOT NULL,
                    last_received_at REAL NOT NULL,
                    last_state TEXT NOT NULL,
                    last_fault_code TEXT,
                    PRIMARY KEY (tenant_id, device_id)
                );
                CREATE TABLE IF NOT EXISTS events (
                    tenant_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    device_timestamp_ms INTEGER NOT NULL,
                    received_at REAL NOT NULL,
                    commit_marker_at REAL NOT NULL,
                    state TEXT NOT NULL,
                    fault_code TEXT,
                    source_class TEXT NOT NULL CHECK (source_class='synthetic'),
                    human_data INTEGER NOT NULL CHECK (human_data=0),
                    canonical_json TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, event_id),
                    UNIQUE (tenant_id, device_id, sequence),
                    FOREIGN KEY (tenant_id, device_id)
                        REFERENCES device_cursors(tenant_id, device_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS events_received_at ON events(received_at);
                CREATE INDEX IF NOT EXISTS events_device_sequence
                    ON events(tenant_id, device_id, sequence);
                CREATE TABLE IF NOT EXISTS deletion_ledger (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    deleted_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, device_id)
                );
                CREATE TABLE IF NOT EXISTS export_ledger (
                    export_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    exported_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('available', 'deleted', 'expired', 'failed'))
                );
                CREATE INDEX IF NOT EXISTS export_ledger_tenant
                    ON export_ledger(tenant_id, exported_at);
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    device_id TEXT,
                    result TEXT NOT NULL,
                    occurred_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS audit_occurred_at ON audit(occurred_at);
                CREATE TABLE IF NOT EXISTS delivery_outbox (
                    tenant_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    priority TEXT NOT NULL CHECK (priority IN ('priority', 'routine')),
                    enqueued_at REAL NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
                    last_attempt_at REAL,
                    next_attempt_at REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'quarantined')),
                    last_error_code TEXT,
                    quarantined_at REAL,
                    manual_replays INTEGER NOT NULL DEFAULT 0 CHECK (manual_replays >= 0),
                    PRIMARY KEY (tenant_id, event_id),
                    FOREIGN KEY (tenant_id, event_id)
                        REFERENCES events(tenant_id, event_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS delivery_outbox_due
                    ON delivery_outbox(tenant_id, status, next_attempt_at, priority, enqueued_at);
                CREATE TABLE IF NOT EXISTS delivery_dead_letter_replays (
                    tenant_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    idempotency_key_hash TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    actor_user_id TEXT NOT NULL,
                    reason_code TEXT NOT NULL,
                    replayed_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, event_id, idempotency_key_hash)
                );
                CREATE INDEX IF NOT EXISTS delivery_dead_letter_replays_expiry
                    ON delivery_dead_letter_replays(replayed_at);
                CREATE TABLE IF NOT EXISTS delivery_state (
                    tenant_id TEXT PRIMARY KEY,
                    last_successful_commit_at REAL,
                    acknowledged_events_total INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS identity_users (
                    user_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('device', 'operator', 'privacy_operator', 'identity_admin', 'worker')),
                    password_salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL,
                    purposes_json TEXT NOT NULL,
                    device_ids_json TEXT NOT NULL,
                    profile_ids_json TEXT NOT NULL,
                    site_ids_json TEXT NOT NULL DEFAULT '[]',
                    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE (tenant_id, user_id)
                );
                CREATE INDEX IF NOT EXISTS identity_users_tenant
                    ON identity_users(tenant_id, enabled);
                CREATE TABLE IF NOT EXISTS identity_sessions (
                    session_id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL UNIQUE,
                    csrf_hash TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    issued_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    revoked_at REAL,
                    replaced_by_session_id TEXT,
                    FOREIGN KEY (tenant_id, user_id)
                        REFERENCES identity_users(tenant_id, user_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS identity_sessions_user_expiry
                    ON identity_sessions(tenant_id, user_id, expires_at);
                CREATE TABLE IF NOT EXISTS security_audit (
                    id INTEGER PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    actor_user_id TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resource_type TEXT NOT NULL,
                    resource_id TEXT,
                    purpose TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    occurred_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS security_audit_tenant_time
                    ON security_audit(tenant_id, occurred_at);
                CREATE INDEX IF NOT EXISTS security_audit_actor_time
                    ON security_audit(tenant_id, actor_user_id, occurred_at);
                CREATE TABLE IF NOT EXISTS device_identity_challenges (
                    challenge_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    device_instance_id TEXT NOT NULL,
                    profile_device_id TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    profile_revision INTEGER NOT NULL,
                    profile_revision_sha256 TEXT NOT NULL,
                    assembly_id TEXT NOT NULL,
                    nonce_sha256 TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    consumed_at REAL,
                    actor_user_id TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_pending_device_enrollment
                    ON device_identity_challenges(tenant_id, device_instance_id)
                    WHERE consumed_at IS NULL;
                CREATE UNIQUE INDEX IF NOT EXISTS one_pending_device_identity_id
                    ON device_identity_challenges(device_id)
                    WHERE consumed_at IS NULL;
                CREATE TABLE IF NOT EXISTS device_identities (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    device_instance_id TEXT NOT NULL,
                    profile_device_id TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    profile_revision INTEGER NOT NULL,
                    profile_revision_sha256 TEXT NOT NULL,
                    assembly_id TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN (
                        'active', 'rotation_pending', 'recovery_required',
                        'revoked', 'factory_reset'
                    )),
                    current_key_epoch INTEGER NOT NULL,
                    key_provider_id TEXT NOT NULL,
                    key_handle_id TEXT NOT NULL,
                    public_key_sha256 TEXT NOT NULL,
                    attestation_sha256 TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    revoked_at REAL,
                    PRIMARY KEY(tenant_id, device_id),
                    UNIQUE(device_id),
                    UNIQUE(tenant_id, device_instance_id)
                );
                CREATE TABLE IF NOT EXISTS device_identity_keys (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    key_epoch INTEGER NOT NULL,
                    provider_id TEXT NOT NULL,
                    handle_id TEXT NOT NULL,
                    public_key_sha256 TEXT NOT NULL,
                    attestation_sha256 TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN (
                        'active', 'revocation_pending', 'revoked', 'destroyed'
                    )),
                    created_at REAL NOT NULL,
                    revoked_at REAL,
                    destroyed_at REAL,
                    PRIMARY KEY(tenant_id, device_id, key_epoch),
                    UNIQUE(tenant_id, provider_id, handle_id),
                    FOREIGN KEY(tenant_id, device_id)
                        REFERENCES device_identities(tenant_id, device_id)
                );
                CREATE TABLE IF NOT EXISTS sensor_device_cursors (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    boot_id TEXT NOT NULL,
                    last_sequence INTEGER NOT NULL,
                    last_event_id TEXT NOT NULL,
                    last_received_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, device_id, boot_id)
                );
                CREATE TABLE IF NOT EXISTS sensor_windows (
                    tenant_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    boot_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    received_at REAL NOT NULL,
                    commit_marker_at REAL NOT NULL,
                    source_class TEXT NOT NULL CHECK (source_class IN ('synthetic','non_human_bench')),
                    human_data INTEGER NOT NULL CHECK (human_data=0),
                    canonical_json TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, event_id),
                    UNIQUE (tenant_id, device_id, boot_id, sequence),
                    FOREIGN KEY (tenant_id, device_id, boot_id)
                        REFERENCES sensor_device_cursors(tenant_id, device_id, boot_id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS sensor_windows_device_sequence
                    ON sensor_windows(tenant_id, device_id, boot_id, sequence);
                CREATE INDEX IF NOT EXISTS sensor_windows_received_at
                    ON sensor_windows(received_at);
            """)
            for table in ("device_identity_challenges", "device_identities"):
                columns = {
                    row[1] for row in db.execute(f"PRAGMA table_info({table})").fetchall()
                }
                if "profile_device_id" not in columns:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN profile_device_id TEXT")
            identity_user_sql = db.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='identity_users'"
            ).fetchone()
            identity_user_columns = {
                row[1] for row in db.execute("PRAGMA table_info(identity_users)").fetchall()
            }
            if (
                identity_user_sql is None
                or "'worker'" not in str(identity_user_sql["sql"])
                or "site_ids_json" not in identity_user_columns
            ):
                # Rebuild both identity tables together so the session foreign key
                # points at the expanded role table without losing live sessions.
                db.execute("PRAGMA foreign_keys=OFF")
                try:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("ALTER TABLE identity_sessions RENAME TO identity_sessions_pre_worker")
                    db.execute("ALTER TABLE identity_users RENAME TO identity_users_pre_worker")
                    db.execute("""
                        CREATE TABLE identity_users (
                            user_id TEXT PRIMARY KEY,
                            tenant_id TEXT NOT NULL,
                            role TEXT NOT NULL CHECK (role IN (
                                'device', 'operator', 'privacy_operator', 'identity_admin', 'worker'
                            )),
                            password_salt BLOB NOT NULL,
                            password_hash BLOB NOT NULL,
                            purposes_json TEXT NOT NULL,
                            device_ids_json TEXT NOT NULL,
                            profile_ids_json TEXT NOT NULL,
                            site_ids_json TEXT NOT NULL DEFAULT '[]',
                            enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
                            created_at REAL NOT NULL,
                            updated_at REAL NOT NULL,
                            UNIQUE (tenant_id, user_id)
                        )
                    """)
                    db.execute("""
                        CREATE TABLE identity_sessions (
                            session_id TEXT PRIMARY KEY,
                            token_hash TEXT NOT NULL UNIQUE,
                            csrf_hash TEXT NOT NULL,
                            user_id TEXT NOT NULL,
                            tenant_id TEXT NOT NULL,
                            issued_at REAL NOT NULL,
                            expires_at REAL NOT NULL,
                            revoked_at REAL,
                            replaced_by_session_id TEXT,
                            FOREIGN KEY (tenant_id, user_id)
                                REFERENCES identity_users(tenant_id, user_id) ON DELETE CASCADE
                        )
                    """)
                    db.execute("""
                        INSERT INTO identity_users (
                            user_id, tenant_id, role, password_salt, password_hash,
                            purposes_json, device_ids_json, profile_ids_json, site_ids_json,
                            enabled, created_at, updated_at
                        )
                        SELECT user_id, tenant_id, role, password_salt, password_hash,
                            purposes_json, device_ids_json, profile_ids_json, '[]',
                            enabled, created_at, updated_at
                        FROM identity_users_pre_worker
                    """)
                    db.execute("""
                        INSERT INTO identity_sessions (
                            session_id, token_hash, csrf_hash, user_id, tenant_id,
                            issued_at, expires_at, revoked_at, replaced_by_session_id
                        )
                        SELECT session_id, token_hash, csrf_hash, user_id, tenant_id,
                            issued_at, expires_at, revoked_at, replaced_by_session_id
                        FROM identity_sessions_pre_worker
                    """)
                    db.execute("DROP TABLE identity_sessions_pre_worker")
                    db.execute("DROP TABLE identity_users_pre_worker")
                    db.execute("""
                        CREATE INDEX IF NOT EXISTS identity_users_tenant
                        ON identity_users(tenant_id, enabled)
                    """)
                    db.execute("""
                        CREATE INDEX IF NOT EXISTS identity_sessions_user_expiry
                        ON identity_sessions(tenant_id, user_id, expires_at)
                    """)
                    violations = db.execute("PRAGMA foreign_key_check").fetchall()
                    if violations:
                        raise GatewayError("identity migration produced a foreign-key violation")
                    db.commit()
                except Exception:
                    db.rollback()
                    raise
                finally:
                    db.execute("PRAGMA foreign_keys=ON")
            delivery_columns = {
                row["name"] for row in db.execute("PRAGMA table_info(delivery_outbox)").fetchall()
            }
            if "quarantined_at" not in delivery_columns:
                db.execute("ALTER TABLE delivery_outbox ADD COLUMN quarantined_at REAL")
            if "manual_replays" not in delivery_columns:
                db.execute(
                    "ALTER TABLE delivery_outbox ADD COLUMN manual_replays INTEGER NOT NULL DEFAULT 0"
                )
            db.execute(
                "UPDATE delivery_outbox SET quarantined_at=enqueued_at "
                "WHERE status='quarantined' AND quarantined_at IS NULL"
            )
            for table in ("events", "sensor_windows"):
                columns = {
                    row[1] for row in db.execute(f"PRAGMA table_info({table})").fetchall()
                }
                if "trace_id" not in columns:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN trace_id TEXT")
                if "traceparent" not in columns:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN traceparent TEXT")
            db.execute(f"PRAGMA user_version={self.SCHEMA_VERSION}")

    def consume_rate_limit(
        self,
        keys: list[tuple[str, str, int]],
        limit: int,
    ) -> bool:
        """Atomically consume all request buckets in the shared SQLite database."""
        if type(limit) is not int or limit <= 0:
            raise GatewayError("rate-limit threshold must be a positive integer")
        if not keys:
            raise GatewayError("at least one rate-limit bucket is required")
        normalized: list[tuple[str, str, int]] = []
        for key in keys:
            if (
                not isinstance(key, tuple)
                or len(key) != 3
                or not isinstance(key[0], str)
                or not key[0]
                or not isinstance(key[1], str)
                or not key[1]
                or type(key[2]) is not int
            ):
                raise GatewayError("rate-limit bucket keys must be (scope, subject, minute) tuples")
            normalized.append(key)
        now = float(self._clock())
        oldest_window = min(key[2] for key in normalized)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    "DELETE FROM rate_limit_windows WHERE window_start < ?",
                    (oldest_window - 2,),
                )
                for scope_key, subject_key, window_start in normalized:
                    db.execute(
                        """
                        INSERT INTO rate_limit_windows (
                            scope_key, subject_key, window_start, request_count, updated_at
                        ) VALUES (?, ?, ?, 1, ?)
                        ON CONFLICT(scope_key, subject_key, window_start)
                        DO UPDATE SET
                            request_count = request_count + 1,
                            updated_at = excluded.updated_at
                        """,
                        (scope_key, subject_key, window_start, now),
                    )
                allowed = True
                for scope_key, subject_key, window_start in normalized:
                    row = db.execute(
                        """
                        SELECT request_count FROM rate_limit_windows
                        WHERE scope_key = ? AND subject_key = ? AND window_start = ?
                        """,
                        (scope_key, subject_key, window_start),
                    ).fetchone()
                    if row is None or int(row["request_count"]) > limit:
                        allowed = False
                db.commit()
                return allowed
            except Exception:
                db.rollback()
                raise

    def begin_idempotency(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        operation: str,
        key: str,
        request_hash: str,
    ) -> tuple[bool, dict | None]:
        """Reserve an idempotency key or return its completed response."""
        if not all(isinstance(value, str) and value for value in (tenant_id, subject_id, operation)):
            raise GatewayError("idempotency scope values must be non-empty strings")
        if not isinstance(key, str) or not key.strip() or len(key.strip()) > 128:
            raise GatewayError("Idempotency-Key must contain 1 to 128 characters")
        if not isinstance(request_hash, str) or len(request_hash) != 64:
            raise GatewayError("idempotency request hash must be a SHA-256 digest")
        key_hash = hashlib.sha256(key.strip().encode("utf-8")).hexdigest()
        now = float(self._clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("DELETE FROM api_idempotency WHERE expires_at <= ?", (now,))
                row = db.execute(
                    """
                    SELECT request_hash, status, response_json
                    FROM api_idempotency
                    WHERE tenant_id = ? AND subject_id = ? AND operation = ? AND key_hash = ?
                    """,
                    (tenant_id, subject_id, operation, key_hash),
                ).fetchone()
                if row is not None:
                    if row["request_hash"] != request_hash:
                        raise ConflictError("Idempotency-Key was reused with a different request")
                    if row["status"] == "completed":
                        response = json.loads(row["response_json"]) if row["response_json"] else None
                        db.commit()
                        return True, response
                    raise ConflictError("Idempotency-Key is already in progress")
                db.execute(
                    """
                    INSERT INTO api_idempotency (
                        tenant_id, subject_id, operation, key_hash, request_hash,
                        status, response_json, created_at, expires_at
                    ) VALUES (?, ?, ?, ?, ?, 'pending', NULL, ?, ?)
                    """,
                    (tenant_id, subject_id, operation, key_hash, request_hash, now, now + 86_400),
                )
                db.commit()
                return False, None
            except Exception:
                db.rollback()
                raise

    def complete_idempotency(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        operation: str,
        key: str,
        response: dict | None,
    ) -> None:
        key_hash = hashlib.sha256(key.strip().encode("utf-8")).hexdigest()
        response_json = (
            json.dumps(response, sort_keys=True, separators=(",", ":"))
            if response is not None
            else None
        )
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                result = db.execute(
                    """
                    UPDATE api_idempotency
                    SET status = 'completed', response_json = ?
                    WHERE tenant_id = ? AND subject_id = ? AND operation = ?
                      AND key_hash = ? AND status = 'pending'
                    """,
                    (response_json, tenant_id, subject_id, operation, key_hash),
                )
                if result.rowcount != 1:
                    raise ConflictError("idempotency reservation is no longer pending")
                db.commit()
            except Exception:
                db.rollback()
                raise

    def abort_idempotency(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        operation: str,
        key: str,
    ) -> None:
        key_hash = hashlib.sha256(key.strip().encode("utf-8")).hexdigest()
        with closing(self._connect()) as db:
            db.execute(
                """
                DELETE FROM api_idempotency
                WHERE tenant_id = ? AND subject_id = ? AND operation = ?
                  AND key_hash = ? AND status = 'pending'
                """,
                (tenant_id, subject_id, operation, key_hash),
            )

    def journal_mode(self) -> str:
        with closing(self._connect()) as db:
            return str(db.execute("PRAGMA journal_mode").fetchone()[0]).lower()

    def integrity_check(self) -> str:
        with closing(self._connect()) as db:
            return str(db.execute("PRAGMA integrity_check").fetchone()[0])

    def _purge(self, db: sqlite3.Connection, now: float) -> dict[str, int]:
        cutoff = now - self.retention_seconds
        expired_dead_letters = db.execute(
            "DELETE FROM delivery_outbox WHERE status='quarantined' AND quarantined_at IS NOT NULL AND quarantined_at <= ?",
            (cutoff,),
        ).rowcount
        expired_replay_keys = db.execute(
            "DELETE FROM delivery_dead_letter_replays WHERE replayed_at <= ?",
            (cutoff,),
        ).rowcount
        expired = db.execute("""
            SELECT c.tenant_id, c.device_id FROM device_cursors c
            WHERE c.last_received_at <= ?
              AND NOT EXISTS (
                  SELECT 1 FROM events e JOIN delivery_outbox o
                    ON o.tenant_id=e.tenant_id AND o.event_id=e.event_id
                  WHERE e.tenant_id=c.tenant_id AND e.device_id=c.device_id
              )
        """, (cutoff,)).fetchall()
        expired_event_sequences = db.execute(
            "SELECT e.tenant_id, e.device_id, MAX(e.sequence) AS max_deleted_sequence "
            "FROM events e WHERE e.received_at <= ? AND NOT EXISTS ("
            "SELECT 1 FROM delivery_outbox o WHERE o.tenant_id=e.tenant_id AND o.event_id=e.event_id"
            ") GROUP BY e.tenant_id, e.device_id",
            (cutoff,),
        ).fetchall()
        for row in expired_event_sequences:
            db.execute(
                "INSERT INTO event_replay_watermarks "
                "(tenant_id, device_id, max_deleted_sequence, updated_at) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(tenant_id, device_id) DO UPDATE SET "
                "max_deleted_sequence=MAX(max_deleted_sequence, excluded.max_deleted_sequence), "
                "updated_at=excluded.updated_at",
                (
                    row["tenant_id"], row["device_id"],
                    int(row["max_deleted_sequence"]), now,
                ),
            )
        for row in expired:
            db.execute("""
                INSERT INTO deletion_ledger(tenant_id, device_id, deleted_at, expires_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(tenant_id, device_id) DO UPDATE SET
                    deleted_at=excluded.deleted_at, expires_at=excluded.expires_at
            """, (row["tenant_id"], row["device_id"], now, now + self.tombstone_retention_seconds))
            db.execute(
                "DELETE FROM device_cursors WHERE tenant_id=? AND device_id=?",
                (row["tenant_id"], row["device_id"]),
            )
        expired_sensor_sequences = db.execute(
            "SELECT tenant_id, device_id, boot_id, MAX(sequence) AS max_deleted_sequence "
            "FROM sensor_windows WHERE received_at <= ? "
            "GROUP BY tenant_id, device_id, boot_id",
            (cutoff,),
        ).fetchall()
        for row in expired_sensor_sequences:
            db.execute(
                "INSERT INTO sensor_replay_watermarks "
                "(tenant_id, device_id, boot_id, max_deleted_sequence, updated_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(tenant_id, device_id, boot_id) DO UPDATE SET "
                "max_deleted_sequence=MAX(max_deleted_sequence, excluded.max_deleted_sequence), "
                "updated_at=excluded.updated_at",
                (
                    row["tenant_id"], row["device_id"], row["boot_id"],
                    int(row["max_deleted_sequence"]), now,
                ),
            )
        old_sensor_windows = db.execute(
            "DELETE FROM sensor_windows WHERE received_at <= ?", (cutoff,)
        ).rowcount
        expired_sensor_cursors = db.execute("""
            SELECT tenant_id, device_id, boot_id FROM sensor_device_cursors
            WHERE last_received_at <= ?
        """, (cutoff,)).fetchall()
        for row in expired_sensor_cursors:
            db.execute("""
                DELETE FROM sensor_device_cursors
                WHERE tenant_id=? AND device_id=? AND boot_id=?
            """, (row["tenant_id"], row["device_id"], row["boot_id"]))
            active_sensor = db.execute("""
                SELECT 1 FROM sensor_device_cursors
                WHERE tenant_id=? AND device_id=? LIMIT 1
            """, (row["tenant_id"], row["device_id"])).fetchone()
            active_events = db.execute("""
                SELECT 1 FROM device_cursors
                WHERE tenant_id=? AND device_id=? LIMIT 1
            """, (row["tenant_id"], row["device_id"])).fetchone()
            if active_sensor is None and active_events is None:
                db.execute("""
                    INSERT INTO deletion_ledger(tenant_id, device_id, deleted_at, expires_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(tenant_id, device_id) DO UPDATE SET
                        deleted_at=excluded.deleted_at, expires_at=excluded.expires_at
                """, (row["tenant_id"], row["device_id"], now, now + self.tombstone_retention_seconds))
        old_events = db.execute("""
            DELETE FROM events WHERE received_at <= ?
              AND NOT EXISTS (
                  SELECT 1 FROM delivery_outbox o
                  WHERE o.tenant_id=events.tenant_id AND o.event_id=events.event_id
              )
        """, (cutoff,)).rowcount
        old_audit = db.execute("""
            DELETE FROM audit
            WHERE occurred_at <= ?
              AND NOT (
                  operation='delete' AND result='tombstoned'
                  AND EXISTS (
                      SELECT 1 FROM deletion_ledger d
                      WHERE d.tenant_id=audit.tenant_id
                        AND d.device_id=audit.device_id
                        AND d.expires_at > ?
                  )
              )
        """, (cutoff, now)).rowcount
        security_cutoff = now - self.audit_retention_seconds
        old_security_audit = db.execute(
            "DELETE FROM security_audit WHERE occurred_at <= ?", (security_cutoff,)
        ).rowcount
        expired_sessions = db.execute(
            "DELETE FROM identity_sessions WHERE expires_at <= ?", (now,)
        ).rowcount
        old_tombstones = db.execute(
            "DELETE FROM deletion_ledger WHERE expires_at <= ?", (now,)
        ).rowcount
        return {
            "devices": len(expired),
            "dead_letters": expired_dead_letters,
            "dead_letter_replay_keys": expired_replay_keys,
            "events": old_events,
            "sensor_windows": old_sensor_windows,
            "audit": old_audit,
            "security_audit": old_security_audit,
            "sessions": expired_sessions,
            "tombstones": old_tombstones,
        }

    def purge_expired(self) -> dict[str, int]:
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                result = self._purge(db, now)
                db.commit()
                return result
            except Exception:
                db.rollback()
                raise

    def append(self, tenant_id: str, event: Event, *, actor_role: str, trace_id: str | None = None, traceparent: str | None = None) -> tuple[dict[str, Any], bool]:
        """Commit before acknowledgement; identical event-ID retries are idempotent."""
        if traceparent is not None:
            parsed_trace = extract_trace_context({"traceparent": traceparent})
            if parsed_trace.status != "valid" or (
                trace_id is not None and parsed_trace.context.trace_id != trace_id
            ):
                raise GatewayError("traceparent is invalid or does not match trace_id")
            trace_id = parsed_trace.context.trace_id
        if trace_id is not None and (
            not isinstance(trace_id, str) or not re.fullmatch(r"[0-9a-f]{32}", trace_id)
            or trace_id == "0" * 32
        ):
            raise GatewayError("trace_id must be a non-zero W3C trace identifier")
        received_at = self._clock()
        canonical = json.dumps(event.as_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, received_at)
                tombstone = db.execute("""
                    SELECT 1 FROM deletion_ledger
                    WHERE tenant_id=? AND device_id=? AND expires_at > ?
                """, (tenant_id, event.device_id, received_at)).fetchone()
                if tombstone is not None:
                    raise DeviceDeletedError("device scope is tombstoned; explicit reprovisioning is required")

                existing = db.execute("""
                    SELECT canonical_json, received_at, commit_marker_at, trace_id, traceparent
                    FROM events WHERE tenant_id=? AND event_id=?
                """, (tenant_id, event.event_id)).fetchone()
                if existing is not None:
                    if existing["canonical_json"] != canonical:
                        raise ConflictError("event_id was already committed with different content")
                    db.commit()
                    result = event.as_dict()
                    result.update({
                        "received_at": existing["received_at"],
                        "commit_marker_at": existing["commit_marker_at"],
                        "acknowledged_at": self._clock(),
                    })
                    return result, True

                priority = "priority" if event.state in {"danger", "fault", "unavailable", "invalid"} else "routine"
                if self.delivery_policy is not None:
                    queued = db.execute("""
                        SELECT COUNT(*) AS events,
                            COALESCE(SUM(LENGTH(e.canonical_json)), 0) AS bytes
                        FROM delivery_outbox o JOIN events e
                          ON e.tenant_id=o.tenant_id AND e.event_id=o.event_id
                        WHERE o.tenant_id=?
                    """, (tenant_id,)).fetchone()
                    max_events = self.delivery_policy.max_events
                    max_bytes = self.delivery_policy.max_bytes
                    if priority == "routine":
                        max_events -= self.delivery_policy.reserved_priority_events
                        max_bytes -= self.delivery_policy.reserved_priority_bytes
                    event_bytes = len(canonical.encode("utf-8"))
                    if int(queued["events"]) + 1 > max_events or int(queued["bytes"]) + event_bytes > max_bytes:
                        raise QueueFullError("delivery outbox capacity exhausted; event was not durably accepted")

                cursor = db.execute("""
                    SELECT last_sequence FROM device_cursors
                    WHERE tenant_id=? AND device_id=?
                """, (tenant_id, event.device_id)).fetchone()
                last_sequence = int(cursor["last_sequence"]) if cursor else 0
                if event.sequence <= last_sequence:
                    raise ConflictError("duplicate or out-of-order device sequence")

                if cursor is None:
                    db.execute("""
                        INSERT INTO device_cursors (
                            tenant_id, device_id, last_sequence, last_event_id,
                            last_received_at, last_state, last_fault_code
                        ) VALUES (?, ?, 0, '', ?, 'unavailable', NULL)
                    """, (tenant_id, event.device_id, received_at))

                commit_marker_at = self._clock()
                db.execute("""
                    INSERT INTO events (
                        tenant_id, event_id, device_id, sequence, device_timestamp_ms,
                        received_at, commit_marker_at, state, fault_code, source_class,
                        human_data, canonical_json, trace_id, traceparent
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """, (
                    tenant_id, event.event_id, event.device_id, event.sequence,
                    event.device_timestamp_ms, received_at, commit_marker_at, event.state,
                    event.fault_code, event.source_class, canonical, trace_id, traceparent,
                ))
                if self.delivery_policy is not None:
                    db.execute("""
                        INSERT INTO delivery_outbox(
                            tenant_id, event_id, priority, enqueued_at, next_attempt_at
                        ) VALUES (?, ?, ?, ?, ?)
                    """, (tenant_id, event.event_id, priority, received_at, received_at))
                db.execute("""
                    UPDATE device_cursors SET last_sequence=?, last_event_id=?,
                        last_received_at=?, last_state=?, last_fault_code=?
                    WHERE tenant_id=? AND device_id=?
                """, (
                    event.sequence, event.event_id, received_at, event.state,
                    event.fault_code, tenant_id, event.device_id,
                ))
                db.execute("""
                    INSERT INTO audit(tenant_id, actor_role, operation, device_id, result, occurred_at)
                    VALUES (?, ?, 'ingest', ?, 'accepted', ?)
                """, (tenant_id, actor_role, event.device_id, received_at))
                db.commit()
                result = event.as_dict()
                result.update({
                    "received_at": received_at,
                    "commit_marker_at": commit_marker_at,
                    "acknowledged_at": self._clock(),
                })
                return result, False
            except Exception:
                db.rollback()
                raise

    def append_sensor_window(
        self, tenant_id: str, window: Mapping[str, Any], *, actor_role: str,
        trace_id: str | None = None, traceparent: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Durably accept one validated sensor window; retries are idempotent."""
        if traceparent is not None:
            parsed_trace = extract_trace_context({"traceparent": traceparent})
            if parsed_trace.status != "valid" or (
                trace_id is not None and parsed_trace.context.trace_id != trace_id
            ):
                raise GatewayError("traceparent is invalid or does not match trace_id")
            trace_id = parsed_trace.context.trace_id
        if trace_id is not None and (
            not isinstance(trace_id, str) or not re.fullmatch(r"[0-9a-f]{32}", trace_id)
            or trace_id == "0" * 32
        ):
            raise GatewayError("trace_id must be a non-zero W3C trace identifier")
        received_at = self._clock()
        canonical = json.dumps(
            window, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        )
        event_id = window["event_id"]
        device_id = window["device_id"]
        boot_id = window["boot_id"]
        sequence = window["sequence"]
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, received_at)
                tombstone = db.execute("""
                    SELECT 1 FROM deletion_ledger
                    WHERE tenant_id=? AND device_id=? AND expires_at > ?
                """, (tenant_id, device_id, received_at)).fetchone()
                if tombstone is not None:
                    raise DeviceDeletedError("device scope is tombstoned; explicit reprovisioning is required")
                existing = db.execute("""
                    SELECT canonical_json, received_at, commit_marker_at, trace_id, traceparent
                    FROM sensor_windows WHERE tenant_id=? AND event_id=?
                """, (tenant_id, event_id)).fetchone()
                if existing is not None:
                    if existing["canonical_json"] != canonical:
                        raise ConflictError("sensor event_id was already committed with different content")
                    db.commit()
                    result = dict(window)
                    result.update({
                        "received_at": existing["received_at"],
                        "commit_marker_at": existing["commit_marker_at"],
                        "acknowledged_at": self._clock(),
                    })
                    return result, True
                cursor = db.execute("""
                    SELECT last_sequence FROM sensor_device_cursors
                    WHERE tenant_id=? AND device_id=? AND boot_id=?
                """, (tenant_id, device_id, boot_id)).fetchone()
                last_sequence = int(cursor["last_sequence"]) if cursor else 0
                if sequence <= last_sequence:
                    raise ConflictError("duplicate or out-of-order sensor-window sequence")
                if cursor is None:
                    db.execute("""
                        INSERT INTO sensor_device_cursors(
                            tenant_id, device_id, boot_id, last_sequence, last_event_id, last_received_at
                        ) VALUES (?, ?, ?, 0, '', ?)
                    """, (tenant_id, device_id, boot_id, received_at))
                commit_marker_at = self._clock()
                db.execute("""
                    INSERT INTO sensor_windows(
                        tenant_id, event_id, device_id, boot_id, sequence, received_at,
                        commit_marker_at, source_class, human_data, canonical_json, trace_id, traceparent
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """, (
                    tenant_id, event_id, device_id, boot_id, sequence, received_at,
                    commit_marker_at, window["source_class"], canonical, trace_id, traceparent,
                ))
                db.execute("""
                    UPDATE sensor_device_cursors
                    SET last_sequence=?, last_event_id=?, last_received_at=?
                    WHERE tenant_id=? AND device_id=? AND boot_id=?
                """, (sequence, event_id, received_at, tenant_id, device_id, boot_id))
                db.execute("""
                    INSERT INTO audit(tenant_id, actor_role, operation, device_id, result, occurred_at)
                    VALUES (?, ?, 'sensor_ingest', ?, 'accepted', ?)
                """, (tenant_id, actor_role, device_id, received_at))
                db.commit()
                result = dict(window)
                result.update({
                    "received_at": received_at,
                    "commit_marker_at": commit_marker_at,
                    "acknowledged_at": self._clock(),
                })
                return result, False
            except Exception:
                db.rollback()
                raise

    def latest_sensor_sequence(self, tenant_id: str, device_id: str, boot_id: str) -> int:
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, now)
                row = db.execute(
                    """
                    SELECT COALESCE(MAX(sequence), 0) AS max_sequence
                    FROM sensor_windows
                    WHERE tenant_id = ? AND device_id = ? AND boot_id = ?
                    """,
                    (tenant_id, device_id, boot_id),
                ).fetchone()
                watermark = db.execute(
                    "SELECT max_deleted_sequence FROM sensor_replay_watermarks "
                    "WHERE tenant_id=? AND device_id=? AND boot_id=?",
                    (tenant_id, device_id, boot_id),
                ).fetchone()
                db.commit()
            except Exception:
                db.rollback()
                raise
        return max(int(row["max_sequence"]), int(watermark["max_deleted_sequence"]) if watermark else 0)

    def replay_sensor_windows_page(
        self,
        tenant_id: str,
        device_id: str,
        boot_id: str,
        *,
        after_sequence: int,
        snapshot_sequence: int,
        limit: int,
    ) -> tuple[list[dict[str, Any]], bool]:
        if (
            not tenant_id or not device_id or not boot_id
            or type(after_sequence) is not int or after_sequence < 0
            or type(snapshot_sequence) is not int or snapshot_sequence < after_sequence
            or type(limit) is not int or not 1 <= limit <= 1000
        ):
            raise GatewayError("sensor replay page requires a valid scope, cursor and limit")
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, now)
                watermark = db.execute(
                    "SELECT max_deleted_sequence FROM sensor_replay_watermarks "
                    "WHERE tenant_id=? AND device_id=? AND boot_id=?",
                    (tenant_id, device_id, boot_id),
                ).fetchone()
                if watermark is not None and after_sequence < int(watermark["max_deleted_sequence"]):
                    raise CursorExpiredError("sensor replay cursor expired because earlier windows were pruned")
                rows = db.execute(
                    """
                    SELECT canonical_json, received_at, commit_marker_at
                    FROM sensor_windows
                    WHERE tenant_id = ? AND device_id = ? AND boot_id = ?
                      AND sequence > ? AND sequence <= ?
                    ORDER BY sequence ASC LIMIT ?
                    """,
                    (tenant_id, device_id, boot_id, after_sequence, snapshot_sequence, limit + 1),
                ).fetchall()
                db.commit()
            except Exception:
                db.rollback()
                raise
        has_more = len(rows) > limit
        result = []
        for row in rows[:limit]:
            window = json.loads(row["canonical_json"])
            window["received_at"] = row["received_at"]
            window["commit_marker_at"] = row["commit_marker_at"]
            result.append(window)
        return result, has_more

    def replay_sensor_windows(
        self, tenant_id: str, device_id: str, boot_id: str, *,
        after_sequence: int = 0, limit: int = 100
    ) -> list[dict[str, Any]]:
        if (not tenant_id or not device_id or not boot_id
                or type(after_sequence) is not int or after_sequence < 0
                or type(limit) is not int or not 1 <= limit <= 1000):
            raise GatewayError("sensor replay requires a valid scope, cursor and limit from 1 to 1000")
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, now)
                rows = db.execute("""
                    SELECT canonical_json, received_at, commit_marker_at
                    FROM sensor_windows
                    WHERE tenant_id=? AND device_id=? AND boot_id=? AND sequence>?
                    ORDER BY sequence ASC LIMIT ?
                """, (tenant_id, device_id, boot_id, after_sequence, limit)).fetchall()
                db.commit()
            except Exception:
                db.rollback()
                raise
        result = []
        for row in rows:
            window = json.loads(row["canonical_json"])
            window["received_at"] = row["received_at"]
            window["commit_marker_at"] = row["commit_marker_at"]
            result.append(window)
        return result

    def claim_delivery_batch(
        self, tenant_id: str, *, jitter_value: float
    ) -> list[dict[str, Any]]:
        policy = self.delivery_policy
        if policy is None:
            raise GatewayError("delivery outbox is disabled")
        if not tenant_id or not math.isfinite(jitter_value) or not 0 <= jitter_value <= 1:
            raise GatewayError("delivery requires a tenant and jitter value in [0, 1]")
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                rows = db.execute("""
                    SELECT o.event_id, o.attempts, e.canonical_json, e.trace_id, e.traceparent
                    FROM delivery_outbox o JOIN events e
                      ON e.tenant_id=o.tenant_id AND e.event_id=o.event_id
                    WHERE o.tenant_id=? AND o.status='pending' AND o.next_attempt_at <= ?
                    ORDER BY CASE o.priority WHEN 'priority' THEN 0 ELSE 1 END,
                        o.enqueued_at ASC, o.event_id ASC
                    LIMIT ?
                """, (tenant_id, now, policy.batch_max_events)).fetchall()
                result = []
                for row in rows:
                    attempts = int(row["attempts"]) + 1
                    exponent = min(attempts - 1, 60)
                    base = min(policy.retry_max_seconds, policy.retry_base_seconds * (2 ** exponent))
                    factor = 1 + ((2 * jitter_value) - 1) * policy.jitter_ratio
                    delay = min(policy.retry_max_seconds, max(0.001, base * factor))
                    db.execute("""
                        UPDATE delivery_outbox SET attempts=?, last_attempt_at=?, next_attempt_at=?
                        WHERE tenant_id=? AND event_id=? AND status='pending'
                    """, (attempts, now, now + delay, tenant_id, row["event_id"]))
                    event = json.loads(row["canonical_json"])
                    if row["trace_id"] is not None:
                        event["trace_id"] = row["trace_id"]
                    if row["traceparent"] is not None:
                        event["_traceparent"] = row["traceparent"]
                    result.append(event)
                db.commit()
                return result
            except Exception:
                db.rollback()
                raise

    def mark_delivery_retryable(
        self, tenant_id: str, event_ids: set[str], reason_code: str
    ) -> None:
        if not reason_code or not reason_code.replace("_", "").isalnum() or len(reason_code) > 48:
            raise GatewayError("delivery error must be a bounded reason code")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                for event_id in event_ids:
                    db.execute("""
                        UPDATE delivery_outbox SET last_error_code=?
                        WHERE tenant_id=? AND event_id=? AND status='pending'
                    """, (reason_code, tenant_id, event_id))
                db.commit()
            except Exception:
                db.rollback()
                raise

    def apply_delivery_outcome(
        self,
        tenant_id: str,
        durable_accepted: set[str],
        retryable: Mapping[str, str],
        permanent: Mapping[str, str],
    ) -> None:
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                for event_id in durable_accepted:
                    db.execute("""
                        DELETE FROM delivery_outbox
                        WHERE tenant_id=? AND event_id=? AND status='pending'
                    """, (tenant_id, event_id))
                if durable_accepted:
                    db.execute("""
                        INSERT INTO delivery_state(tenant_id, last_successful_commit_at, acknowledged_events_total)
                        VALUES (?, ?, ?)
                        ON CONFLICT(tenant_id) DO UPDATE SET
                            last_successful_commit_at=excluded.last_successful_commit_at,
                            acknowledged_events_total=delivery_state.acknowledged_events_total + excluded.acknowledged_events_total
                    """, (tenant_id, now, len(durable_accepted)))
                for event_id, reason in retryable.items():
                    db.execute("""
                        UPDATE delivery_outbox SET last_error_code=?
                        WHERE tenant_id=? AND event_id=? AND status='pending'
                    """, (reason, tenant_id, event_id))
                for event_id, reason in permanent.items():
                    db.execute("""
                        UPDATE delivery_outbox SET status='quarantined', last_error_code=?, quarantined_at=?
                        WHERE tenant_id=? AND event_id=? AND status='pending'
                    """, (reason, now, tenant_id, event_id))
                db.commit()
            except Exception:
                db.rollback()
                raise

    def list_quarantined_delivery(
        self, tenant_id: str, device_ids: set[str] | frozenset[str], *, limit: int = 50
    ) -> list[dict[str, Any]]:
        if (
            not isinstance(tenant_id, str) or not tenant_id
            or not isinstance(device_ids, (set, frozenset)) or not device_ids
            or any(not isinstance(item, str) or not item for item in device_ids)
            or type(limit) is not int or not 1 <= limit <= 100
        ):
            raise GatewayError("dead-letter inspection requires an explicit tenant/device scope and limit 1..100")
        placeholders = ",".join("?" for _ in device_ids)
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT o.event_id, o.priority, o.enqueued_at, o.attempts, o.last_error_code, "
                "o.quarantined_at, o.manual_replays, e.device_id, e.sequence, e.state, e.received_at "
                "FROM delivery_outbox o JOIN events e "
                "ON e.tenant_id=o.tenant_id AND e.event_id=o.event_id "
                f"WHERE o.tenant_id=? AND o.status='quarantined' AND e.device_id IN ({placeholders}) "
                "ORDER BY o.quarantined_at DESC, o.event_id ASC LIMIT ?",
                (tenant_id, *sorted(device_ids), limit),
            ).fetchall()
        # Deliberately omit canonical_json and all event payload fields.
        return [{
            "event_id": row["event_id"],
            "device_id": row["device_id"],
            "sequence": int(row["sequence"]),
            "state": row["state"],
            "priority": row["priority"],
            "reason_code": row["last_error_code"],
            "attempts": int(row["attempts"]),
            "manual_replays": int(row["manual_replays"]),
            "enqueued_at": float(row["enqueued_at"]),
            "quarantined_at": float(row["quarantined_at"] or row["enqueued_at"]),
        } for row in rows]

    def replay_quarantined_delivery(
        self,
        tenant_id: str,
        device_ids: set[str] | frozenset[str],
        event_id: str,
        *,
        idempotency_key_hash: str,
        request_hash: str,
        actor_user_id: str,
        reason_code: str,
        max_manual_replays: int = 3,
    ) -> dict[str, Any]:
        if (
            not isinstance(tenant_id, str) or not tenant_id
            or not isinstance(event_id, str) or not event_id
            or not isinstance(device_ids, (set, frozenset)) or not device_ids
            or not isinstance(idempotency_key_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", idempotency_key_hash)
            or not isinstance(request_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", request_hash)
            or not isinstance(actor_user_id, str) or not actor_user_id
            or not isinstance(reason_code, str) or not re.fullmatch(r"[a-z][a-z0-9_.:-]{0,63}", reason_code)
            or type(max_manual_replays) is not int or not 1 <= max_manual_replays <= 10
        ):
            raise GatewayError("dead-letter replay metadata is invalid")
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                prior = db.execute(
                    "SELECT request_hash, reason_code FROM delivery_dead_letter_replays "
                    "WHERE tenant_id=? AND event_id=? AND idempotency_key_hash=?",
                    (tenant_id, event_id, idempotency_key_hash),
                ).fetchone()
                if prior is not None:
                    if prior["request_hash"] != request_hash or prior["reason_code"] != reason_code:
                        raise ConflictError("dead-letter idempotency key was reused with different replay data")
                    row = db.execute(
                        "SELECT manual_replays FROM delivery_outbox WHERE tenant_id=? AND event_id=?",
                        (tenant_id, event_id),
                    ).fetchone()
                    db.commit()
                    return {
                        "event_id": event_id, "replayed": False, "idempotent_replay": True,
                        "manual_replays": int(row["manual_replays"]) if row else None,
                    }
                placeholders = ",".join("?" for _ in device_ids)
                row = db.execute(
                    "SELECT o.status, o.manual_replays, e.device_id FROM delivery_outbox o "
                    "JOIN events e ON e.tenant_id=o.tenant_id AND e.event_id=o.event_id "
                    f"WHERE o.tenant_id=? AND o.event_id=? AND e.device_id IN ({placeholders})",
                    (tenant_id, event_id, *sorted(device_ids)),
                ).fetchone()
                if row is None:
                    raise GatewayError("dead-letter item not found in the authorized device scope")
                if row["status"] != "quarantined":
                    raise ConflictError("only a quarantined delivery can be replayed")
                replay_count = int(row["manual_replays"])
                if replay_count >= max_manual_replays:
                    raise ConflictError("dead-letter manual replay limit reached")
                replay_count += 1
                db.execute(
                    "UPDATE delivery_outbox SET status='pending', last_error_code=NULL, "
                    "next_attempt_at=?, quarantined_at=NULL, manual_replays=? "
                    "WHERE tenant_id=? AND event_id=? AND status='quarantined'",
                    (now, replay_count, tenant_id, event_id),
                )
                db.execute(
                    "INSERT INTO delivery_dead_letter_replays "
                    "(tenant_id,event_id,idempotency_key_hash,request_hash,actor_user_id,reason_code,replayed_at) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (tenant_id, event_id, idempotency_key_hash, request_hash, actor_user_id, reason_code, now),
                )
                db.commit()
                return {
                    "event_id": event_id, "replayed": True, "idempotent_replay": False,
                    "manual_replays": replay_count,
                }
            except Exception:
                db.rollback()
                raise

    def delivery_metrics(self, tenant_id: str) -> dict[str, Any]:
        if not tenant_id:
            raise GatewayError("delivery metrics require one explicit tenant scope")
        now = self._clock()
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT o.status, o.priority, COUNT(*) AS events,
                    COALESCE(SUM(LENGTH(e.canonical_json)), 0) AS bytes,
                    MIN(o.enqueued_at) AS oldest_enqueued_at,
                    COALESCE(SUM(o.attempts), 0) AS attempts
                FROM delivery_outbox o JOIN events e
                  ON e.tenant_id=o.tenant_id AND e.event_id=o.event_id
                WHERE o.tenant_id=?
                GROUP BY o.status, o.priority
            """, (tenant_id,)).fetchall()
            state = db.execute("""
                SELECT last_successful_commit_at, acknowledged_events_total
                FROM delivery_state WHERE tenant_id=?
            """, (tenant_id,)).fetchone()
        result = {
            "pending": {"priority": {"events": 0, "bytes": 0}, "routine": {"events": 0, "bytes": 0}},
            "quarantined": {"priority": {"events": 0, "bytes": 0}, "routine": {"events": 0, "bytes": 0}},
            "oldest_age_seconds": 0.0,
            "attempts_total": 0,
            "last_successful_commit_at": None,
            "acknowledged_events_total": 0,
        }
        oldest = None
        for row in rows:
            bucket = result[row["status"]][row["priority"]]
            bucket["events"] = int(row["events"])
            bucket["bytes"] = int(row["bytes"])
            result["attempts_total"] += int(row["attempts"])
            if row["oldest_enqueued_at"] is not None:
                oldest = row["oldest_enqueued_at"] if oldest is None else min(oldest, row["oldest_enqueued_at"])
        if oldest is not None:
            result["oldest_age_seconds"] = max(0.0, now - oldest)
        if state is not None:
            result["last_successful_commit_at"] = state["last_successful_commit_at"]
            result["acknowledged_events_total"] = int(state["acknowledged_events_total"])
        return result

    def latest(
        self, tenant_id: str, device_id: str, *, stale_after_seconds: int | None
    ) -> dict[str, Any] | None:
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, now)
                row = db.execute("""
                    SELECT device_id, last_sequence, last_event_id, last_received_at,
                        last_state, last_fault_code
                    FROM device_cursors WHERE tenant_id=? AND device_id=?
                """, (tenant_id, device_id)).fetchone()
                if row is None:
                    db.commit()
                    return None
                event = db.execute("""
                    SELECT device_timestamp_ms, commit_marker_at
                    FROM events WHERE tenant_id=? AND event_id=?
                """, (tenant_id, row["last_event_id"])).fetchone()
                db.commit()
            except Exception:
                db.rollback()
                raise
        age = now - row["last_received_at"]
        if stale_after_seconds is None or age < 0:
            freshness = "unknown"
        elif age > stale_after_seconds:
            freshness = "stale"
        else:
            freshness = "current"
        if row["last_state"] == "stale":
            freshness = "stale"
        return {
            "device_id": row["device_id"],
            "sequence": row["last_sequence"],
            "event_id": row["last_event_id"],
            "device_timestamp_ms": event["device_timestamp_ms"] if event else None,
            "received_at": row["last_received_at"],
            "commit_marker_at": event["commit_marker_at"] if event else None,
            "state": row["last_state"],
            "fault_code": row["last_fault_code"],
            "freshness": freshness,
        }

    def latest_event_sequence(self, tenant_id: str, device_id: str) -> int:
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, now)
                row = db.execute(
                    """
                    SELECT COALESCE(MAX(sequence), 0) AS max_sequence
                    FROM events WHERE tenant_id = ? AND device_id = ?
                    """,
                    (tenant_id, device_id),
                ).fetchone()
                watermark = db.execute(
                    "SELECT max_deleted_sequence FROM event_replay_watermarks "
                    "WHERE tenant_id=? AND device_id=?",
                    (tenant_id, device_id),
                ).fetchone()
                db.commit()
            except Exception:
                db.rollback()
                raise
        return max(int(row["max_sequence"]), int(watermark["max_deleted_sequence"]) if watermark else 0)

    def replay_page(
        self,
        tenant_id: str,
        device_id: str,
        *,
        after_sequence: int,
        snapshot_sequence: int,
        limit: int,
    ) -> tuple[list[dict[str, Any]], bool]:
        if (
            not tenant_id or not device_id
            or type(after_sequence) is not int or after_sequence < 0
            or type(snapshot_sequence) is not int or snapshot_sequence < after_sequence
            or type(limit) is not int or not 1 <= limit <= 1000
        ):
            raise GatewayError("event replay page requires a valid scope, cursor and limit")
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, now)
                watermark = db.execute(
                    "SELECT max_deleted_sequence FROM event_replay_watermarks "
                    "WHERE tenant_id=? AND device_id=?",
                    (tenant_id, device_id),
                ).fetchone()
                if watermark is not None and after_sequence < int(watermark["max_deleted_sequence"]):
                    raise CursorExpiredError("event replay cursor expired because earlier events were pruned")
                rows = db.execute(
                    """
                    SELECT canonical_json, received_at, commit_marker_at
                    FROM events
                    WHERE tenant_id = ? AND device_id = ?
                      AND sequence > ? AND sequence <= ?
                    ORDER BY sequence ASC LIMIT ?
                    """,
                    (tenant_id, device_id, after_sequence, snapshot_sequence, limit + 1),
                ).fetchall()
                db.commit()
            except Exception:
                db.rollback()
                raise
        has_more = len(rows) > limit
        result = []
        for row in rows[:limit]:
            event = json.loads(row["canonical_json"])
            event["received_at"] = row["received_at"]
            event["commit_marker_at"] = row["commit_marker_at"]
            result.append(event)
        return result, has_more

    def replay(
        self, tenant_id: str, device_id: str, *, after_sequence: int = 0
    ) -> list[dict[str, Any]]:
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, now)
                rows = db.execute("""
                    SELECT canonical_json, received_at, commit_marker_at
                    FROM events WHERE tenant_id=? AND device_id=? AND sequence>?
                    ORDER BY sequence ASC
                """, (tenant_id, device_id, after_sequence)).fetchall()
                db.commit()
            except Exception:
                db.rollback()
                raise
        result = []
        for row in rows:
            event = json.loads(row["canonical_json"])
            event["received_at"] = row["received_at"]
            event["commit_marker_at"] = row["commit_marker_at"]
            result.append(event)
        return result

    def recent_events(
        self, tenant_id: str, device_id: str, *, limit: int = 100
    ) -> list[dict[str, Any]]:
        """Return a bounded newest-first window in ascending sequence order."""
        if (
            not isinstance(tenant_id, str) or not tenant_id
            or not isinstance(device_id, str) or not device_id
            or type(limit) is not int or not 1 <= limit <= 100
        ):
            raise GatewayError("recent event query requires tenant, device, and a limit from 1 to 100")
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, now)
                rows = db.execute("""
                    SELECT canonical_json, received_at, commit_marker_at
                    FROM events
                    WHERE tenant_id=? AND device_id=?
                    ORDER BY sequence DESC
                    LIMIT ?
                """, (tenant_id, device_id, limit)).fetchall()
                db.commit()
            except Exception:
                db.rollback()
                raise
        result = []
        for row in rows:
            event = json.loads(row["canonical_json"])
            event["received_at"] = row["received_at"]
            event["commit_marker_at"] = row["commit_marker_at"]
            result.append(event)
        result.reverse()
        return result

    def delete_device(
        self, tenant_id: str, device_id: str, *, actor_role: str
    ) -> dict[str, Any]:
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, now)
                existing = db.execute("""
                    SELECT expires_at FROM deletion_ledger
                    WHERE tenant_id=? AND device_id=?
                """, (tenant_id, device_id)).fetchone()
                if existing is not None and existing["expires_at"] > now:
                    db.commit()
                    return {"deleted_events": 0, "already_deleted": True}
                deleted = int(db.execute(
                    "SELECT COUNT(*) FROM events WHERE tenant_id=? AND device_id=?",
                    (tenant_id, device_id),
                ).fetchone()[0])
                deleted_sensor_windows = int(db.execute(
                    "SELECT COUNT(*) FROM sensor_windows WHERE tenant_id=? AND device_id=?",
                    (tenant_id, device_id),
                ).fetchone()[0])
                db.execute(
                    "DELETE FROM sensor_device_cursors WHERE tenant_id=? AND device_id=?",
                    (tenant_id, device_id),
                )
                db.execute(
                    "DELETE FROM device_cursors WHERE tenant_id=? AND device_id=?",
                    (tenant_id, device_id),
                )
                db.execute("""
                    INSERT INTO deletion_ledger(tenant_id, device_id, deleted_at, expires_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(tenant_id, device_id) DO UPDATE SET
                        deleted_at=excluded.deleted_at, expires_at=excluded.expires_at
                """, (tenant_id, device_id, now, now + self.tombstone_retention_seconds))
                db.execute("""
                    INSERT INTO audit(tenant_id, actor_role, operation, device_id, result, occurred_at)
                    VALUES (?, ?, 'delete', ?, 'tombstoned', ?)
                """, (tenant_id, actor_role, device_id, now))
                db.commit()
                return {"deleted_events": deleted, "deleted_sensor_windows": deleted_sensor_windows, "already_deleted": False}
            except Exception:
                db.rollback()
                raise

    def create_identity_user(
        self,
        *,
        user_id: str,
        tenant_id: str,
        role: str,
        password_salt: bytes,
        password_hash: bytes,
        purposes_json: str,
        device_ids_json: str,
        profile_ids_json: str,
        now: float,
        site_ids_json: str = "[]",
    ) -> None:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("""
                    INSERT INTO identity_users(
                        user_id, tenant_id, role, password_salt, password_hash,
                        purposes_json, device_ids_json, profile_ids_json, site_ids_json, enabled,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """, (
                    user_id, tenant_id, role, password_salt, password_hash,
                    purposes_json, device_ids_json, profile_ids_json, site_ids_json, now, now,
                ))
                db.commit()
            except Exception:
                db.rollback()
                raise

    def get_identity_user(self, user_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM identity_users WHERE user_id=?", (user_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def create_identity_session(
        self,
        *,
        session_id: str,
        token_hash: str,
        csrf_hash: str,
        user_id: str,
        tenant_id: str,
        issued_at: float,
        expires_at: float,
    ) -> None:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                user = db.execute("""
                    SELECT enabled FROM identity_users
                    WHERE tenant_id=? AND user_id=?
                """, (tenant_id, user_id)).fetchone()
                if user is None or not user["enabled"]:
                    raise GatewayError("identity is disabled or unavailable")
                db.execute("""
                    INSERT INTO identity_sessions(
                        session_id, token_hash, csrf_hash, user_id, tenant_id,
                        issued_at, expires_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    session_id, token_hash, csrf_hash, user_id, tenant_id,
                    issued_at, expires_at,
                ))
                db.commit()
            except Exception:
                db.rollback()
                raise

    def get_identity_session(self, token_hash: str) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute("""
                SELECT s.session_id, s.token_hash, s.csrf_hash, s.user_id, s.tenant_id,
                    s.issued_at, s.expires_at, s.revoked_at, s.replaced_by_session_id,
                    u.role, u.purposes_json, u.device_ids_json, u.profile_ids_json, u.site_ids_json, u.enabled
                FROM identity_sessions s
                JOIN identity_users u
                  ON u.tenant_id=s.tenant_id AND u.user_id=s.user_id
                WHERE s.token_hash=?
            """, (token_hash,)).fetchone()
        return dict(row) if row is not None else None

    def rotate_identity_session(
        self,
        *,
        old_token_hash: str,
        new_session_id: str,
        new_token_hash: str,
        new_csrf_hash: str,
        issued_at: float,
        expires_at: float,
    ) -> bool:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                old = db.execute("""
                    SELECT s.user_id, s.tenant_id, u.enabled
                    FROM identity_sessions s JOIN identity_users u
                      ON u.tenant_id=s.tenant_id AND u.user_id=s.user_id
                    WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at>?
                """, (old_token_hash, issued_at)).fetchone()
                if old is None or not old["enabled"]:
                    db.rollback()
                    return False
                db.execute("""
                    INSERT INTO identity_sessions(
                        session_id, token_hash, csrf_hash, user_id, tenant_id,
                        issued_at, expires_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    new_session_id, new_token_hash, new_csrf_hash,
                    old["user_id"], old["tenant_id"], issued_at, expires_at,
                ))
                updated = db.execute("""
                    UPDATE identity_sessions
                    SET revoked_at=?, replaced_by_session_id=?
                    WHERE token_hash=? AND revoked_at IS NULL AND expires_at>?
                """, (issued_at, new_session_id, old_token_hash, issued_at)).rowcount
                if updated != 1:
                    db.rollback()
                    return False
                db.commit()
                return True
            except Exception:
                db.rollback()
                raise

    def revoke_identity_session(self, token_hash: str, now: float) -> bool:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                updated = db.execute("""
                    UPDATE identity_sessions SET revoked_at=?
                    WHERE token_hash=? AND revoked_at IS NULL AND expires_at>?
                """, (now, token_hash, now)).rowcount
                db.commit()
                return updated == 1
            except Exception:
                db.rollback()
                raise

    def disable_identity_user(self, user_id: str, tenant_id: str, now: float) -> bool:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                updated = db.execute("""
                    UPDATE identity_users SET enabled=0, updated_at=?
                    WHERE user_id=? AND tenant_id=? AND enabled=1
                """, (now, user_id, tenant_id)).rowcount
                if updated:
                    db.execute("""
                        UPDATE identity_sessions SET revoked_at=?
                        WHERE user_id=? AND tenant_id=? AND revoked_at IS NULL
                    """, (now, user_id, tenant_id))
                db.commit()
                return updated == 1
            except Exception:
                db.rollback()
                raise

    def append_security_audit(
        self,
        *,
        tenant_id: str,
        actor_user_id: str,
        actor_role: str,
        action: str,
        resource_type: str,
        resource_id: str | None,
        purpose: str,
        outcome: str,
        occurred_at: float,
    ) -> None:
        with closing(self._connect()) as db:
            db.execute("""
                INSERT INTO security_audit(
                    tenant_id, actor_user_id, actor_role, action, resource_type,
                    resource_id, purpose, outcome, occurred_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                tenant_id, actor_user_id, actor_role, action, resource_type,
                resource_id, purpose, outcome, occurred_at,
            ))

    def list_security_audit(
        self, tenant_id: str, *, limit: int = 100
    ) -> list[dict[str, Any]]:
        if not tenant_id or type(limit) is not int or not 1 <= limit <= 1000:
            raise GatewayError("security audit query requires one tenant and a bounded limit")
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT id, tenant_id, actor_user_id, actor_role, action,
                    resource_type, resource_id, purpose, outcome, occurred_at
                FROM security_audit
                WHERE tenant_id=?
                ORDER BY occurred_at DESC, id DESC
                LIMIT ?
            """, (tenant_id, limit)).fetchall()
        return [dict(row) for row in rows]

    def export_events(
        self, tenant_id: str, device_id: str, *, max_events: int = 10000
    ) -> list[dict[str, Any]]:
        if (
            not tenant_id or not device_id
            or type(max_events) is not int or not 1 <= max_events <= 100000
        ):
            raise GatewayError("export requires a tenant, device, and bounded event limit")
        now = self._clock()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._purge(db, now)
                rows = db.execute("""
                    SELECT canonical_json, received_at, commit_marker_at
                    FROM events WHERE tenant_id=? AND device_id=?
                    ORDER BY sequence ASC LIMIT ?
                """, (tenant_id, device_id, max_events + 1)).fetchall()
                if len(rows) > max_events:
                    raise GatewayError("export exceeds the configured event limit")
                db.commit()
            except Exception:
                db.rollback()
                raise
        result = []
        for row in rows:
            event = json.loads(row["canonical_json"])
            event["received_at"] = row["received_at"]
            event["commit_marker_at"] = row["commit_marker_at"]
            result.append(event)
        return result

    def record_export(
        self, *, export_id: str, tenant_id: str, device_id: str,
        purpose: str, destination: str, exported_at: float, expires_at: float,
    ) -> None:
        if (
            not export_id or not tenant_id or not device_id
            or purpose != "export_operational_metadata"
            or not destination
            or not math.isfinite(exported_at) or not math.isfinite(expires_at)
            or expires_at <= exported_at
        ):
            raise GatewayError("export inventory metadata is invalid")
        with closing(self._connect()) as db:
            db.execute("""
                INSERT INTO export_ledger(
                    export_id, tenant_id, device_id, purpose, destination,
                    exported_at, expires_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'available')
            """, (
                export_id, tenant_id, device_id, purpose, destination,
                exported_at, expires_at,
            ))

    def get_export(self, tenant_id: str, export_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM export_ledger WHERE tenant_id=? AND export_id=?",
                (tenant_id, export_id),
            ).fetchone()
        return dict(row) if row is not None else None

    def list_exports(self, tenant_id: str, *, limit: int = 1000) -> list[dict[str, Any]]:
        if not tenant_id or type(limit) is not int or not 1 <= limit <= 1000:
            raise GatewayError("export inventory query requires a tenant and bounded limit")
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT * FROM export_ledger WHERE tenant_id=?
                ORDER BY exported_at DESC, export_id ASC LIMIT ?
            """, (tenant_id, limit)).fetchall()
        return [dict(row) for row in rows]

    def list_expired_exports(
        self, tenant_id: str, *, now: float, limit: int = 1000
    ) -> list[dict[str, Any]]:
        if (
            not tenant_id or type(now) not in (int, float) or not math.isfinite(now)
            or type(limit) is not int or not 1 <= limit <= 1000
        ):
            raise GatewayError("expired export query requires tenant, finite time, and bounded limit")
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT * FROM export_ledger
                WHERE tenant_id=? AND status='available' AND expires_at <= ?
                ORDER BY expires_at ASC, export_id ASC LIMIT ?
            """, (tenant_id, now, limit)).fetchall()
        return [dict(row) for row in rows]

    def update_export_status(self, tenant_id: str, export_id: str, status: str) -> bool:
        if status not in {"deleted", "expired", "failed"}:
            raise GatewayError("export status transition is invalid")
        with closing(self._connect()) as db:
            cursor = db.execute("""
                UPDATE export_ledger SET status=?
                WHERE tenant_id=? AND export_id=? AND status IN ('available', 'expired', 'failed')
            """, (status, tenant_id, export_id))
            return cursor.rowcount == 1

    def list_active_tombstones(self) -> list[dict[str, Any]]:
        now = self._clock()
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT tenant_id, device_id, deleted_at, expires_at
                FROM deletion_ledger WHERE expires_at > ?
                ORDER BY tenant_id, device_id
            """, (now,)).fetchall()
        return [dict(row) for row in rows]

    def list_replay_watermarks(self) -> dict[str, list[dict[str, Any]]]:
        """Return monotonic replay watermarks needed to prevent stale data resurrection."""
        with closing(self._connect()) as db:
            event_rows = db.execute("""
                SELECT tenant_id, device_id, max_deleted_sequence, updated_at
                FROM event_replay_watermarks
                ORDER BY tenant_id, device_id
            """).fetchall()
            sensor_rows = db.execute("""
                SELECT tenant_id, device_id, boot_id, max_deleted_sequence, updated_at
                FROM sensor_replay_watermarks
                ORDER BY tenant_id, device_id, boot_id
            """).fetchall()
        return {
            "event_replay_watermarks": [dict(row) for row in event_rows],
            "sensor_replay_watermarks": [dict(row) for row in sensor_rows],
        }

    def prune_export_metadata(self, *, now: float | None = None) -> int:
        current = self._clock() if now is None else now
        if type(current) not in (int, float) or not math.isfinite(current):
            raise GatewayError("export metadata pruning requires a finite timestamp")
        with closing(self._connect()) as db:
            cursor = db.execute("""
                DELETE FROM export_ledger
                WHERE status IN ('deleted', 'expired', 'failed')
                  AND exported_at <= ?
            """, (current - self.audit_retention_seconds,))
            return cursor.rowcount

