"""SQLite WAL storage for minimized operational events with bounded replay metadata."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class GatewayError(ValueError):
    """A rejected gateway operation."""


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

    def as_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "device_id": self.device_id,
            "sequence": self.sequence,
            "device_timestamp_ms": self.device_timestamp_ms,
            "state": self.state,
            "fault_code": self.fault_code,
            "source_class": self.source_class,
            "human_data": self.human_data,
        }


class SQLiteStore:
    """Durable event store with explicit event and tombstone retention lifetimes."""

    SCHEMA_VERSION = 2

    def __init__(
        self,
        path: str | Path,
        *,
        retention_seconds: int,
        tombstone_retention_seconds: int,
        clock=time.time,
    ) -> None:
        if type(retention_seconds) is not int or retention_seconds <= 0:
            raise GatewayError("a positive finite operational-metadata retention TTL is required")
        if type(tombstone_retention_seconds) is not int or tombstone_retention_seconds <= 0:
            raise GatewayError("a positive finite tombstone retention TTL is required")
        if tombstone_retention_seconds < retention_seconds:
            raise GatewayError("tombstone retention must be at least event retention")
        self.path = str(path)
        self.retention_seconds = retention_seconds
        self.tombstone_retention_seconds = tombstone_retention_seconds
        self._clock = clock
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
            elif version not in {0, self.SCHEMA_VERSION}:
                raise GatewayError(f"unsupported gateway database schema version: {version}")

            db.executescript("""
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
            """)
            db.execute(f"PRAGMA user_version={self.SCHEMA_VERSION}")

    def journal_mode(self) -> str:
        with closing(self._connect()) as db:
            return str(db.execute("PRAGMA journal_mode").fetchone()[0]).lower()

    def integrity_check(self) -> str:
        with closing(self._connect()) as db:
            return str(db.execute("PRAGMA integrity_check").fetchone()[0])

    def _purge(self, db: sqlite3.Connection, now: float) -> dict[str, int]:
        cutoff = now - self.retention_seconds
        expired = db.execute("""
            SELECT tenant_id, device_id FROM device_cursors
            WHERE last_received_at <= ?
        """, (cutoff,)).fetchall()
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
        old_events = db.execute("DELETE FROM events WHERE received_at <= ?", (cutoff,)).rowcount
        old_audit = db.execute("DELETE FROM audit WHERE occurred_at <= ?", (cutoff,)).rowcount
        old_tombstones = db.execute(
            "DELETE FROM deletion_ledger WHERE expires_at <= ?", (now,)
        ).rowcount
        return {
            "devices": len(expired),
            "events": old_events,
            "audit": old_audit,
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

    def append(self, tenant_id: str, event: Event, *, actor_role: str) -> tuple[dict[str, Any], bool]:
        """Commit before acknowledgement; identical event-ID retries are idempotent."""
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
                    SELECT canonical_json, received_at, commit_marker_at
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
                        human_data, canonical_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """, (
                    tenant_id, event.event_id, event.device_id, event.sequence,
                    event.device_timestamp_ms, received_at, commit_marker_at, event.state,
                    event.fault_code, event.source_class, canonical,
                ))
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
                return {"deleted_events": deleted, "already_deleted": False}
            except Exception:
                db.rollback()
                raise
