"""SQLite WAL storage for synthetic/minimized operational gateway events."""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class GatewayError(ValueError):
    """A rejected gateway operation."""


@dataclass(frozen=True)
class Event:
    device_id: str
    sequence: int
    device_timestamp_ms: int
    state: str
    fault_code: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "sequence": self.sequence,
            "device_timestamp_ms": self.device_timestamp_ms,
            "state": self.state,
            "fault_code": self.fault_code,
        }


class SQLiteStore:
    """Durable event store; requires an explicit finite metadata retention TTL."""

    def __init__(self, path: str | Path, *, retention_seconds: int, clock=time.time) -> None:
        if type(retention_seconds) is not int or retention_seconds <= 0:
            raise GatewayError("a positive finite operational-metadata retention TTL is required")
        self.path = str(path)
        self.retention_seconds = retention_seconds
        self._clock = clock
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA synchronous=FULL")
        return connection

    def _initialize(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS events (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    device_timestamp_ms INTEGER NOT NULL,
                    received_at REAL NOT NULL,
                    state TEXT NOT NULL,
                    fault_code TEXT,
                    PRIMARY KEY (tenant_id, device_id, sequence)
                );
                CREATE INDEX IF NOT EXISTS events_received_at ON events(received_at);
                CREATE TABLE IF NOT EXISTS device_cursors (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    last_sequence INTEGER NOT NULL,
                    PRIMARY KEY (tenant_id, device_id)
                );
                CREATE TABLE IF NOT EXISTS deletion_ledger (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    deleted_at REAL NOT NULL,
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
            """)

    def journal_mode(self) -> str:
        with self._connect() as db:
            row = db.execute("PRAGMA journal_mode").fetchone()
            return str(row[0]).lower()

    def integrity_check(self) -> str:
        with self._connect() as db:
            return str(db.execute("PRAGMA integrity_check").fetchone()[0])

    def append(self, tenant_id: str, event: Event, *, actor_role: str) -> None:
        now = self._clock()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("DELETE FROM events WHERE received_at < ?", (now - self.retention_seconds,))
                db.execute("DELETE FROM audit WHERE occurred_at < ?", (now - self.retention_seconds,))
                tombstone = db.execute(
                    "SELECT 1 FROM deletion_ledger WHERE tenant_id=? AND device_id=?",
                    (tenant_id, event.device_id),
                ).fetchone()
                if tombstone:
                    raise GatewayError("device scope is tombstoned; explicit reprovisioning is required")
                cursor = db.execute(
                    "SELECT last_sequence FROM device_cursors WHERE tenant_id=? AND device_id=?",
                    (tenant_id, event.device_id),
                ).fetchone()
                latest = int(cursor[0]) if cursor else 0
                if event.sequence <= latest:
                    raise GatewayError("duplicate or out-of-order sequence")
                db.execute(
                    """INSERT INTO events
                       (tenant_id, device_id, sequence, device_timestamp_ms, received_at, state, fault_code)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (tenant_id, event.device_id, event.sequence, event.device_timestamp_ms,
                     now, event.state, event.fault_code),
                )
                db.execute(
                    """INSERT INTO device_cursors(tenant_id, device_id, last_sequence)
                       VALUES (?, ?, ?)
                       ON CONFLICT(tenant_id, device_id) DO UPDATE SET last_sequence=excluded.last_sequence""",
                    (tenant_id, event.device_id, event.sequence),
                )
                db.execute(
                    """INSERT INTO audit
                       (tenant_id, actor_role, operation, device_id, result, occurred_at)
                       VALUES (?, ?, 'ingest', ?, 'accepted', ?)""",
                    (tenant_id, actor_role, event.device_id, now),
                )
                db.commit()
            except Exception:
                db.rollback()
                raise

    def latest(self, tenant_id: str, device_id: str) -> dict[str, Any] | None:
        now = self._clock()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM events WHERE received_at < ?", (now - self.retention_seconds,))
            db.execute("DELETE FROM audit WHERE occurred_at < ?", (now - self.retention_seconds,))
            row = db.execute(
                """SELECT device_id, sequence, device_timestamp_ms, state, fault_code, received_at
                   FROM events WHERE tenant_id=? AND device_id=?
                   ORDER BY sequence DESC LIMIT 1""",
                (tenant_id, device_id),
            ).fetchone()
            db.commit()
        if row is None:
            return None
        return {
            "device_id": row["device_id"], "sequence": row["sequence"],
            "device_timestamp_ms": row["device_timestamp_ms"], "state": row["state"],
            "fault_code": row["fault_code"],
            "freshness": "stale" if now - row["received_at"] > 30 else "current",
        }

    def replay(self, tenant_id: str, device_id: str, *, after_sequence: int = 0) -> list[dict[str, Any]]:
        now = self._clock()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM events WHERE received_at < ?", (now - self.retention_seconds,))
            db.execute("DELETE FROM audit WHERE occurred_at < ?", (now - self.retention_seconds,))
            rows = db.execute(
                """SELECT device_id, sequence, device_timestamp_ms, state, fault_code
                   FROM events WHERE tenant_id=? AND device_id=? AND sequence>?
                   ORDER BY sequence ASC""",
                (tenant_id, device_id, after_sequence),
            ).fetchall()
            db.commit()
        return [Event(row["device_id"], row["sequence"], row["device_timestamp_ms"],
                      row["state"], row["fault_code"]).as_dict() for row in rows]

    def delete_device(self, tenant_id: str, device_id: str, *, actor_role: str) -> None:
        now = self._clock()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("DELETE FROM events WHERE tenant_id=? AND device_id=?", (tenant_id, device_id))
                db.execute(
                    """INSERT INTO deletion_ledger(tenant_id, device_id, deleted_at) VALUES (?, ?, ?)
                       ON CONFLICT(tenant_id, device_id) DO NOTHING""",
                    (tenant_id, device_id, now),
                )
                db.execute(
                    """INSERT INTO audit
                       (tenant_id, actor_role, operation, device_id, result, occurred_at)
                       VALUES (?, ?, 'delete', ?, 'tombstoned', ?)""",
                    (tenant_id, actor_role, device_id, now),
                )
                db.commit()
            except Exception:
                db.rollback()
                raise
