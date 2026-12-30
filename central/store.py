"""SQLite WAL storage for tenant/site-isolated central Gateway events."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence


class CentralError(ValueError):
    """A rejected central-service operation."""


class CentralAuthorizationError(CentralError):
    """The authenticated Gateway is not authorized for the requested scope."""


class CentralConflictError(CentralError):
    """An event identity or device sequence conflicts with durable state."""


class CentralDeletedDeviceError(CentralError):
    """A device tombstone blocks stale event replay or recreation."""


class CentralStorageError(CentralError):
    """A storage failure prevented a durable acknowledgement."""


class CentralCursorExpiredError(CentralError):
    """A replay cursor predates retained events and would silently omit history."""

    def __init__(self, minimum_cursor: int, *, tenant_id: str, site_id: str,
                 snapshot: list[dict[str, Any]]) -> None:
        self.minimum_cursor = minimum_cursor
        self.tenant_id = tenant_id
        self.site_id = site_id
        self.snapshot = snapshot
        self.resume_cursor = max(minimum_cursor, int(snapshot[-1]["id"])) if snapshot else minimum_cursor
        super().__init__("replay cursor expired; a bounded retained-event snapshot is required")


@dataclass(frozen=True)
class SiteGateway:
    tenant_id: str
    site_id: str
    gateway_id: str
    certificate_sha256: str
    enabled: bool
    identity_revision: int


class CentralStore:
    SCHEMA_VERSION = 4

    def __init__(self, path: str | Path, *, retention_seconds: int,
                 tombstone_retention_seconds: int, clock=time.time) -> None:
        if type(retention_seconds) is not int or retention_seconds <= 0:
            raise CentralError("event retention must be explicitly positive")
        if type(tombstone_retention_seconds) is not int or tombstone_retention_seconds < retention_seconds:
            raise CentralError("tombstone retention must be at least event retention")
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
        try:
            with closing(self._connect()) as db:
                mode = db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
                if str(mode).lower() != "wal":
                    raise CentralStorageError("SQLite WAL mode could not be enabled")
                version = int(db.execute("PRAGMA user_version").fetchone()[0])
                if version > self.SCHEMA_VERSION:
                    raise CentralStorageError("database schema is newer than this central service")
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS site_gateways (
                        tenant_id TEXT NOT NULL,
                        site_id TEXT NOT NULL,
                        gateway_id TEXT NOT NULL,
                        certificate_sha256 TEXT NOT NULL UNIQUE,
                        enabled INTEGER NOT NULL CHECK(enabled IN (0, 1)),
                        identity_revision INTEGER NOT NULL DEFAULT 1 CHECK(identity_revision > 0),
                        created_at REAL NOT NULL,
                        last_received_at REAL,
                        PRIMARY KEY (tenant_id, site_id, gateway_id)
                    );
                    CREATE TABLE IF NOT EXISTS events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        tenant_id TEXT NOT NULL,
                        site_id TEXT NOT NULL,
                        gateway_id TEXT NOT NULL,
                        event_id TEXT NOT NULL,
                        device_id TEXT NOT NULL,
                        sequence INTEGER NOT NULL,
                        device_timestamp_ms INTEGER NOT NULL,
                        state TEXT NOT NULL,
                        fault_code TEXT,
                        source_class TEXT NOT NULL,
                        human_data INTEGER NOT NULL CHECK(human_data = 0),
                        payload_sha256 TEXT NOT NULL,
                        received_at REAL NOT NULL,
                        UNIQUE (tenant_id, site_id, event_id),
                        UNIQUE (tenant_id, site_id, device_id, sequence),
                        FOREIGN KEY (tenant_id, site_id, gateway_id)
                          REFERENCES site_gateways(tenant_id, site_id, gateway_id)
                    );
                    CREATE INDEX IF NOT EXISTS events_scope_cursor
                      ON events(tenant_id, site_id, id);
                    CREATE INDEX IF NOT EXISTS events_device_sequence
                      ON events(tenant_id, site_id, device_id, sequence);
                    CREATE INDEX IF NOT EXISTS events_retention ON events(received_at);
                    CREATE TABLE IF NOT EXISTS device_tombstones (
                        tenant_id TEXT NOT NULL,
                        site_id TEXT NOT NULL,
                        device_id TEXT NOT NULL,
                        deleted_at REAL NOT NULL,
                        expires_at REAL NOT NULL,
                        PRIMARY KEY (tenant_id, site_id, device_id)
                    );
                    CREATE INDEX IF NOT EXISTS tombstones_expiry ON device_tombstones(expires_at);
                    CREATE TABLE IF NOT EXISTS event_retention_watermarks (
                        tenant_id TEXT NOT NULL,
                        site_id TEXT NOT NULL,
                        max_deleted_id INTEGER NOT NULL CHECK(max_deleted_id > 0),
                        updated_at REAL NOT NULL,
                        PRIMARY KEY (tenant_id, site_id)
                    );
                """)
                event_columns = {row["name"] for row in db.execute("PRAGMA table_info(events)")}
                if "trace_id" not in event_columns:
                    db.execute("ALTER TABLE events ADD COLUMN trace_id TEXT")
                columns = {row["name"] for row in db.execute("PRAGMA table_info(site_gateways)")}
                if "identity_revision" not in columns:
                    db.execute(
                        "ALTER TABLE site_gateways ADD COLUMN identity_revision "
                        "INTEGER NOT NULL DEFAULT 1 CHECK(identity_revision > 0)"
                    )
                if version < self.SCHEMA_VERSION:
                    db.execute(f"PRAGMA user_version={self.SCHEMA_VERSION}")
        except sqlite3.Error as exc:
            raise CentralStorageError("central database initialization failed") from exc

    @staticmethod
    def _site(row: sqlite3.Row | None) -> SiteGateway | None:
        if row is None:
            return None
        return SiteGateway(row["tenant_id"], row["site_id"], row["gateway_id"],
                           row["certificate_sha256"], bool(row["enabled"]), int(row["identity_revision"]))

    def register_site_gateway(self, tenant_id: str, site_id: str, gateway_id: str,
                              certificate_sha256: str) -> SiteGateway:
        from .auth import validate_fingerprint
        for label, value in (("tenant", tenant_id), ("site", site_id), ("gateway", gateway_id)):
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", value):
                raise CentralError(f"{label} identifier is invalid")
        try:
            fingerprint = validate_fingerprint(certificate_sha256)
        except ValueError as exc:
            raise CentralError(str(exc)) from exc
        try:
            with closing(self._connect()) as db:
                db.execute(
                    "INSERT INTO site_gateways (tenant_id, site_id, gateway_id, certificate_sha256, enabled, identity_revision, created_at, last_received_at) "
                    "VALUES (?, ?, ?, ?, 1, 1, ?, NULL)",
                    (tenant_id, site_id, gateway_id, fingerprint, float(self._clock())),
                )
                row = db.execute(
                    "SELECT * FROM site_gateways WHERE tenant_id=? AND site_id=? AND gateway_id=?",
                    (tenant_id, site_id, gateway_id),
                ).fetchone()
                return self._site(row)
        except sqlite3.IntegrityError as exc:
            existing = self.site_for_certificate(fingerprint)
            if (existing is not None and existing.tenant_id == tenant_id
                    and existing.site_id == site_id and existing.gateway_id == gateway_id):
                return existing
            raise CentralConflictError("site Gateway identity or certificate is already registered") from exc
        except sqlite3.Error as exc:
            raise CentralStorageError("site Gateway registration failed") from exc

    def site_for_certificate(self, certificate_sha256: str) -> SiteGateway | None:
        try:
            with closing(self._connect()) as db:
                row = db.execute(
                    "SELECT * FROM site_gateways WHERE certificate_sha256=? AND enabled=1",
                    (certificate_sha256,),
                ).fetchone()
                return self._site(row)
        except sqlite3.Error as exc:
            raise CentralStorageError("site Gateway identity lookup failed") from exc

    def rotate_site_gateway_certificate(self, tenant_id: str, site_id: str, gateway_id: str,
                                        new_certificate_sha256: str, *, expected_revision: int) -> SiteGateway:
        from .auth import validate_fingerprint
        try:
            fingerprint = validate_fingerprint(new_certificate_sha256)
        except ValueError as exc:
            raise CentralError(str(exc)) from exc
        if type(expected_revision) is not int or expected_revision <= 0:
            raise CentralError("expected identity revision must be positive")
        try:
            with closing(self._connect()) as db:
                changed = db.execute(
                    "UPDATE site_gateways SET certificate_sha256=?, identity_revision=identity_revision+1, "
                    "enabled=1 WHERE tenant_id=? AND site_id=? AND gateway_id=? AND identity_revision=?",
                    (fingerprint, tenant_id, site_id, gateway_id, expected_revision),
                ).rowcount
                if changed != 1:
                    raise CentralConflictError("site Gateway identity revision changed or registration is absent")
                row = db.execute(
                    "SELECT * FROM site_gateways WHERE tenant_id=? AND site_id=? AND gateway_id=?",
                    (tenant_id, site_id, gateway_id),
                ).fetchone()
                return self._site(row)
        except sqlite3.IntegrityError as exc:
            raise CentralConflictError("replacement certificate is already assigned to another Gateway") from exc
        except sqlite3.Error as exc:
            raise CentralStorageError("site Gateway certificate rotation failed") from exc

    def revoke_site_gateway(self, tenant_id: str, site_id: str, gateway_id: str,
                            *, expected_revision: int) -> None:
        if type(expected_revision) is not int or expected_revision <= 0:
            raise CentralError("expected identity revision must be positive")
        try:
            with closing(self._connect()) as db:
                changed = db.execute(
                    "UPDATE site_gateways SET enabled=0, identity_revision=identity_revision+1 "
                    "WHERE tenant_id=? AND site_id=? AND gateway_id=? AND identity_revision=?",
                    (tenant_id, site_id, gateway_id, expected_revision),
                ).rowcount
                if changed != 1:
                    raise CentralConflictError("site Gateway identity revision changed or registration is absent")
        except sqlite3.Error as exc:
            raise CentralStorageError("site Gateway revocation failed") from exc

    def ingest_batch(
        self, site: SiteGateway, events: Sequence[dict[str, Any]],
        *, trace_ids: dict[str, str] | None = None,
    ) -> list[str]:
        now = float(self._clock())
        if trace_ids is None:
            trace_ids = {}
        if not isinstance(trace_ids, dict) or set(trace_ids) - {event.get("event_id") for event in events}:
            raise CentralError("trace metadata contains an event outside the batch")
        if any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value) or value == "0" * 32
               for value in trace_ids.values()):
            raise CentralError("trace metadata contains an invalid trace identifier")
        accepted: list[str] = []
        db: sqlite3.Connection | None = None
        try:
            db = self._connect()
            db.execute("BEGIN IMMEDIATE")
            current = db.execute(
                "SELECT enabled, certificate_sha256, identity_revision FROM site_gateways "
                "WHERE tenant_id=? AND site_id=? AND gateway_id=?",
                (site.tenant_id, site.site_id, site.gateway_id),
            ).fetchone()
            if (current is None or not current["enabled"]
                    or current["certificate_sha256"] != site.certificate_sha256
                    or int(current["identity_revision"]) != site.identity_revision):
                raise CentralAuthorizationError("site Gateway registration is no longer active")
            for event in events:
                tombstone = db.execute(
                    "SELECT expires_at FROM device_tombstones "
                    "WHERE tenant_id=? AND site_id=? AND device_id=?",
                    (site.tenant_id, site.site_id, event["device_id"]),
                ).fetchone()
                if tombstone is not None and float(tombstone["expires_at"]) > now:
                    raise CentralDeletedDeviceError("device is tombstoned; stale replay is rejected")
                if tombstone is not None:
                    db.execute(
                        "DELETE FROM device_tombstones WHERE tenant_id=? AND site_id=? AND device_id=?",
                        (site.tenant_id, site.site_id, event["device_id"]),
                    )
                canonical = json.dumps(event, sort_keys=True, separators=(",", ":"), allow_nan=False)
                digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
                prior = db.execute(
                    "SELECT payload_sha256, trace_id FROM events WHERE tenant_id=? AND site_id=? AND event_id=?",
                    (site.tenant_id, site.site_id, event["event_id"]),
                ).fetchone()
                if prior is not None:
                    if prior["payload_sha256"] != digest:
                        raise CentralConflictError("event ID was reused with different content")
                    trace_id = trace_ids.get(event["event_id"])
                    if trace_id is not None and prior["trace_id"] is None:
                        db.execute(
                            "UPDATE events SET trace_id=? WHERE tenant_id=? AND site_id=? AND event_id=?",
                            (trace_id, site.tenant_id, site.site_id, event["event_id"]),
                        )
                    accepted.append(event["event_id"])
                    continue
                sequence = db.execute(
                    "SELECT event_id FROM events WHERE tenant_id=? AND site_id=? AND device_id=? AND sequence=?",
                    (site.tenant_id, site.site_id, event["device_id"], event["sequence"]),
                ).fetchone()
                if sequence is not None:
                    raise CentralConflictError("device sequence is already bound to another event")
                db.execute(
                    "INSERT INTO events (tenant_id, site_id, gateway_id, event_id, device_id, sequence, "
                    "device_timestamp_ms, state, fault_code, source_class, human_data, payload_sha256, received_at, trace_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)",
                    (site.tenant_id, site.site_id, site.gateway_id, event["event_id"], event["device_id"],
                     event["sequence"], event["device_timestamp_ms"], event["state"], event["fault_code"],
                     event["source_class"], digest, now, trace_ids.get(event["event_id"])),
                )
                accepted.append(event["event_id"])
            db.execute(
                "UPDATE site_gateways SET last_received_at=? WHERE tenant_id=? AND site_id=? AND gateway_id=?",
                (now, site.tenant_id, site.site_id, site.gateway_id),
            )
            db.commit()
            return accepted
        except CentralError:
            if db is not None:
                try:
                    db.rollback()
                except sqlite3.Error:
                    pass
            raise
        except sqlite3.Error as exc:
            if db is not None:
                try:
                    db.rollback()
                except sqlite3.Error:
                    pass
            raise CentralStorageError(
                "central event transaction failed; no durable acknowledgement was issued"
            ) from exc
        finally:
            if db is not None:
                db.close()

    def fleet(self, tenant_id: str, site_id: str) -> list[dict[str, Any]]:
        try:
            with closing(self._connect()) as db:
                rows = db.execute(
                    "SELECT device_id, MAX(received_at) AS last_received_at, COUNT(*) AS event_count "
                    "FROM events WHERE tenant_id=? AND site_id=? GROUP BY device_id ORDER BY device_id",
                    (tenant_id, site_id),
                ).fetchall()
                result = []
                for row in rows:
                    latest = db.execute(
                        "SELECT sequence, state, fault_code, source_class FROM events "
                        "WHERE tenant_id=? AND site_id=? AND device_id=? ORDER BY sequence DESC LIMIT 1",
                        (tenant_id, site_id, row["device_id"]),
                    ).fetchone()
                    sequences = [int(item["sequence"]) for item in db.execute(
                        "SELECT sequence FROM events WHERE tenant_id=? AND site_id=? AND device_id=? "
                        "ORDER BY sequence", (tenant_id, site_id, row["device_id"]),
                    ).fetchall()]
                    gaps = sum(max(0, right - left - 1) for left, right in zip(sequences, sequences[1:]))
                    result.append({
                        "device_id": row["device_id"], "last_sequence": latest["sequence"],
                        "state": latest["state"], "fault_code": latest["fault_code"],
                        "source_class": latest["source_class"], "last_received_at": row["last_received_at"],
                        "event_count": row["event_count"], "sequence_gap_count": gaps,
                    })
                return result
        except sqlite3.Error as exc:
            raise CentralStorageError("fleet state query failed") from exc

    def fleet_page(
        self,
        tenant_id: str,
        site_id: str,
        *,
        after_device_id: str,
        snapshot_id: int,
        limit: int,
    ) -> tuple[list[dict[str, Any]], bool]:
        if (
            not tenant_id or not site_id
            or not isinstance(after_device_id, str) or len(after_device_id) > 128
            or type(snapshot_id) is not int or snapshot_id < 0
            or type(limit) is not int or not 1 <= limit <= 200
        ):
            raise CentralError("fleet page scope, cursor or limit is invalid")
        try:
            with closing(self._connect()) as db:
                rows = db.execute(
                    "SELECT device_id, MAX(received_at) AS last_received_at, COUNT(*) AS event_count "
                    "FROM events WHERE tenant_id=? AND site_id=? AND id<=? AND device_id>? "
                    "GROUP BY device_id ORDER BY device_id LIMIT ?",
                    (tenant_id, site_id, snapshot_id, after_device_id, limit + 1),
                ).fetchall()
                has_more = len(rows) > limit
                result = []
                for row in rows[:limit]:
                    latest = db.execute(
                        "SELECT sequence, state, fault_code, source_class FROM events "
                        "WHERE tenant_id=? AND site_id=? AND device_id=? AND id<=? "
                        "ORDER BY sequence DESC LIMIT 1",
                        (tenant_id, site_id, row["device_id"], snapshot_id),
                    ).fetchone()
                    sequences = [
                        int(item["sequence"])
                        for item in db.execute(
                            "SELECT sequence FROM events WHERE tenant_id=? AND site_id=? "
                            "AND device_id=? AND id<=? ORDER BY sequence",
                            (tenant_id, site_id, row["device_id"], snapshot_id),
                        ).fetchall()
                    ]
                    gaps = sum(
                        max(0, right - left - 1)
                        for left, right in zip(sequences, sequences[1:])
                    )
                    if latest is None:
                        continue
                    result.append({
                        "device_id": row["device_id"],
                        "last_sequence": latest["sequence"],
                        "state": latest["state"],
                        "fault_code": latest["fault_code"],
                        "source_class": latest["source_class"],
                        "last_received_at": row["last_received_at"],
                        "event_count": row["event_count"],
                        "sequence_gap_count": gaps,
                    })
                return result, has_more
        except sqlite3.Error as exc:
            raise CentralStorageError("fleet page query failed") from exc

    def device(self, tenant_id: str, site_id: str, device_id: str) -> dict[str, Any] | None:
        return next((item for item in self.fleet(tenant_id, site_id) if item["device_id"] == device_id), None)

    def site_status(self, tenant_id: str, site_id: str) -> dict[str, Any]:
        try:
            with closing(self._connect()) as db:
                row = db.execute(
                    "SELECT MAX(last_received_at) AS last_received_at, COUNT(*) AS gateway_count "
                    "FROM site_gateways WHERE tenant_id=? AND site_id=? AND enabled=1",
                    (tenant_id, site_id),
                ).fetchone()
                counts = db.execute(
                    "SELECT COUNT(DISTINCT device_id) AS device_count, COUNT(*) AS event_count "
                    "FROM events WHERE tenant_id=? AND site_id=?",
                    (tenant_id, site_id),
                ).fetchone()
                return {
                    "tenant_id": tenant_id, "site_id": site_id,
                    "gateway_count": int(row["gateway_count"]),
                    "device_count": int(counts["device_count"]),
                    "event_count": int(counts["event_count"]),
                    "last_received_at": row["last_received_at"],
                }
        except sqlite3.Error as exc:
            raise CentralStorageError("site status query failed") from exc

    def latest_event_id(self, tenant_id: str, site_id: str) -> int:
        try:
            with closing(self._connect()) as db:
                row = db.execute(
                    "SELECT COALESCE(MAX(id), 0) AS max_id FROM events WHERE tenant_id=? AND site_id=?",
                    (tenant_id, site_id),
                ).fetchone()
                return int(row["max_id"])
        except sqlite3.Error as exc:
            raise CentralStorageError("event replay snapshot query failed") from exc

    def replay(
        self,
        tenant_id: str,
        site_id: str,
        *,
        after_id: int = 0,
        snapshot_id: int | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        if (
            type(after_id) is not int or after_id < 0
            or (snapshot_id is not None and (type(snapshot_id) is not int or snapshot_id < after_id))
            or type(limit) is not int or not 1 <= limit <= 1001
        ):
            raise CentralError("replay cursor, snapshot and limit are outside the supported bounds")
        if snapshot_id is None:
            snapshot_id = self.latest_event_id(tenant_id, site_id)
        try:
            with closing(self._connect()) as db:
                watermark = db.execute(
                    "SELECT max_deleted_id FROM event_retention_watermarks WHERE tenant_id=? AND site_id=?",
                    (tenant_id, site_id),
                ).fetchone()
                if watermark is not None and after_id < int(watermark["max_deleted_id"]):
                    snapshot_rows = db.execute(
                        "SELECT id, event_id, device_id, sequence, device_timestamp_ms, state, fault_code, "
                        "source_class, received_at, trace_id FROM events WHERE tenant_id=? AND site_id=? "
                        "ORDER BY id DESC LIMIT 100",
                        (tenant_id, site_id),
                    ).fetchall()
                    snapshot = [dict(row) for row in reversed(snapshot_rows)]
                    raise CentralCursorExpiredError(
                        int(watermark["max_deleted_id"]), tenant_id=tenant_id,
                        site_id=site_id, snapshot=snapshot,
                    )
                rows = db.execute(
                    "SELECT id, event_id, device_id, sequence, device_timestamp_ms, state, fault_code, "
                    "source_class, received_at, trace_id FROM events WHERE tenant_id=? AND site_id=? "
                    "AND id>? AND id<=? ORDER BY id LIMIT ?",
                    (tenant_id, site_id, after_id, snapshot_id, limit),
                ).fetchall()
                return [dict(row) for row in rows]
        except sqlite3.Error as exc:
            raise CentralStorageError("event replay query failed") from exc

    def delete_device(self, tenant_id: str, site_id: str, device_id: str) -> None:
        now = float(self._clock())
        try:
            with closing(self._connect()) as db:
                db.execute("BEGIN IMMEDIATE")
                deleted = db.execute(
                    "SELECT MAX(id) AS max_deleted_id FROM events "
                    "WHERE tenant_id=? AND site_id=? AND device_id=?",
                    (tenant_id, site_id, device_id),
                ).fetchone()
                if deleted is not None and deleted["max_deleted_id"] is not None:
                    db.execute(
                        "INSERT INTO event_retention_watermarks "
                        "(tenant_id, site_id, max_deleted_id, updated_at) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(tenant_id, site_id) DO UPDATE SET "
                        "max_deleted_id=MAX(max_deleted_id, excluded.max_deleted_id), "
                        "updated_at=excluded.updated_at",
                        (tenant_id, site_id, int(deleted["max_deleted_id"]), now),
                    )
                db.execute(
                    "DELETE FROM events WHERE tenant_id=? AND site_id=? AND device_id=?",
                    (tenant_id, site_id, device_id),
                )
                db.execute(
                    "INSERT INTO device_tombstones VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(tenant_id, site_id, device_id) DO UPDATE SET "
                    "deleted_at=excluded.deleted_at, expires_at=excluded.expires_at",
                    (tenant_id, site_id, device_id, now, now + self.tombstone_retention_seconds),
                )
                db.commit()
        except sqlite3.Error as exc:
            raise CentralStorageError("device deletion transaction failed") from exc

    def purge_expired(self) -> dict[str, int]:
        now = float(self._clock())
        cutoff = now - self.retention_seconds
        try:
            with closing(self._connect()) as db:
                db.execute("BEGIN IMMEDIATE")
                deleted_scopes = db.execute(
                    "SELECT tenant_id, site_id, MAX(id) AS max_deleted_id FROM events "
                    "WHERE received_at < ? GROUP BY tenant_id, site_id",
                    (cutoff,),
                ).fetchall()
                for scope in deleted_scopes:
                    db.execute(
                        "INSERT INTO event_retention_watermarks "
                        "(tenant_id, site_id, max_deleted_id, updated_at) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(tenant_id, site_id) DO UPDATE SET "
                        "max_deleted_id=MAX(max_deleted_id, excluded.max_deleted_id), "
                        "updated_at=excluded.updated_at",
                        (scope["tenant_id"], scope["site_id"], int(scope["max_deleted_id"]), now),
                    )
                events = db.execute(
                    "DELETE FROM events WHERE received_at < ?", (cutoff,),
                ).rowcount
                tombstones = db.execute(
                    "DELETE FROM device_tombstones WHERE expires_at <= ?", (now,),
                ).rowcount
                db.commit()
                return {"events": int(events), "tombstones": int(tombstones)}
        except sqlite3.Error as exc:
            raise CentralStorageError("retention transaction failed") from exc

    def backup_to(self, destination: str | Path) -> None:
        """Create a read-only-source online backup with integrity and foreign-key validation."""
        backup_database_from_path(self.path, destination)

    def export_recovery_state(self, destination: str | Path, *, now: float | None = None) -> dict[str, Any]:
        return export_recovery_state_from_path(self.path, destination, now=now)

    def reconcile_recovery_state(
        self, ledger_path: str | Path, *, now: float | None = None
    ) -> dict[str, Any]:
        return reconcile_recovery_state_from_path(self.path, ledger_path, now=now)

    def health(self) -> dict[str, str]:
        try:
            with closing(self._connect()) as db:
                result = db.execute("PRAGMA quick_check").fetchone()[0]
                if result != "ok":
                    return {"status": "degraded", "storage": "integrity_check_failed"}
                return {"status": "ok", "storage": "wal"}
        except sqlite3.Error:
            return {"status": "degraded", "storage": "unavailable"}





def backup_database_from_path(
    database_path: str | Path,
    destination: str | Path,
) -> dict[str, Any]:
    """Create a consistent Central SQLite snapshot without opening the live DB for writes."""
    source_path = Path(database_path).expanduser().resolve(strict=True)
    target_path = Path(destination).expanduser().resolve()
    if target_path == source_path or target_path.exists():
        raise CentralStorageError("backup destination must be a new file separate from the live database")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(target_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    source = None
    target = None
    try:
        source = sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True, timeout=5.0)
        target = sqlite3.connect(str(target_path), timeout=5.0)
        source.backup(target)
        version = int(target.execute("PRAGMA user_version").fetchone()[0])
        if version != CentralStore.SCHEMA_VERSION:
            raise CentralStorageError("backup schema version does not match the running Central service")
        integrity = target.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_errors = target.execute("PRAGMA foreign_key_check").fetchall()
        if integrity != "ok" or foreign_key_errors:
            raise CentralStorageError("database backup failed integrity or foreign-key validation")
        target.execute("PRAGMA journal_mode=DELETE")
        target.close()
        target = None
        source.close()
        source = None
        return {
            "path": str(target_path),
            "sha256": _recovery_sha256(target_path),
            "schema_version": version,
            "integrity": integrity,
            "foreign_key_errors": 0,
        }
    except Exception as exc:
        if target is not None:
            target.close()
        if source is not None:
            source.close()
        target_path.unlink(missing_ok=True)
        if isinstance(exc, CentralStorageError):
            raise
        raise CentralStorageError("database backup failed") from exc

_RECOVERY_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _recovery_write_private(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise


def _recovery_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def export_recovery_state_from_path(
    database_path: str | Path,
    destination: str | Path,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Export active device tombstones and monotonic event-retention watermarks read-only."""
    source_path = Path(database_path).expanduser().resolve(strict=True)
    target = Path(destination).expanduser()
    if target.resolve() == source_path or target.exists():
        raise CentralStorageError("recovery-state destination must be a new separate file")
    exported_at = float(time.time() if now is None else now)
    if not (exported_at >= 0 and exported_at < float("inf")):
        raise CentralStorageError("recovery-state export requires a finite timestamp")
    connection = None
    try:
        connection = sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True, timeout=5.0)
        connection.row_factory = sqlite3.Row
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if not {"device_tombstones", "event_retention_watermarks"} <= tables:
            raise CentralStorageError("Central database does not contain the supported recovery schema")
        database_schema_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if database_schema_version != CentralStore.SCHEMA_VERSION:
            raise CentralStorageError("Central recovery export requires the current schema version")
        tombstones = [
            dict(row) for row in connection.execute(
                "SELECT tenant_id, site_id, device_id, deleted_at, expires_at "
                "FROM device_tombstones WHERE expires_at > ? "
                "ORDER BY tenant_id, site_id, device_id",
                (exported_at,),
            ).fetchall()
        ]
        watermarks = [
            dict(row) for row in connection.execute(
                "SELECT tenant_id, site_id, max_deleted_id, updated_at "
                "FROM event_retention_watermarks ORDER BY tenant_id, site_id"
            ).fetchall()
        ]
    except sqlite3.Error as exc:
        raise CentralStorageError("Central recovery-state export failed") from exc
    finally:
        if connection is not None:
            connection.close()
    payload = {
        "schema_version": 1,
        "database_schema_version": database_schema_version,
        "created_at": exported_at,
        "device_tombstones": tombstones,
        "event_retention_watermarks": watermarks,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    envelope = {"payload": payload, "sha256": hashlib.sha256(canonical).hexdigest()}
    raw = json.dumps(envelope, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    _recovery_write_private(target, raw)
    return {
        "path": str(target),
        "sha256": _recovery_sha256(target),
        "tombstone_count": len(tombstones),
        "watermark_count": len(watermarks),
        "created_at": exported_at,
    }


def _load_central_recovery_state(path: str | Path) -> dict[str, Any]:
    try:
        envelope = json.loads(Path(path).read_text(encoding="ascii"))
        payload = envelope["payload"]
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
        if (
            not isinstance(envelope, dict)
            or not isinstance(payload, dict)
            or set(envelope) != {"payload", "sha256"}
            or hashlib.sha256(canonical).hexdigest() != envelope["sha256"]
            or set(payload) != {
                "schema_version", "database_schema_version", "created_at",
                "device_tombstones", "event_retention_watermarks",
            }
            or payload["schema_version"] != 1
            or payload["database_schema_version"] != CentralStore.SCHEMA_VERSION
            or type(payload["created_at"]) not in (int, float)
            or type(payload["created_at"]) not in (int, float)
            or not (payload["created_at"] >= 0 and payload["created_at"] < float("inf"))
            or not isinstance(payload["device_tombstones"], list)
            or not isinstance(payload["event_retention_watermarks"], list)
        ):
            raise ValueError("Central recovery-state envelope is invalid")
        for row in payload["device_tombstones"]:
            if (
                not isinstance(row, dict)
                or set(row) != {"tenant_id", "site_id", "device_id", "deleted_at", "expires_at"}
                or any(not isinstance(row[k], str) or not _RECOVERY_ID.fullmatch(row[k]) for k in ("tenant_id", "site_id", "device_id"))
                or type(row["deleted_at"]) not in (int, float)
                or type(row["expires_at"]) not in (int, float)
                or not (row["deleted_at"] >= 0 and row["deleted_at"] < float("inf"))
                or not (row["expires_at"] > row["deleted_at"] and row["expires_at"] < float("inf"))
            ):
                raise ValueError("Central recovery-state tombstone is invalid")
        for row in payload["event_retention_watermarks"]:
            if (
                not isinstance(row, dict)
                or set(row) != {"tenant_id", "site_id", "max_deleted_id", "updated_at"}
                or any(not isinstance(row[k], str) or not _RECOVERY_ID.fullmatch(row[k]) for k in ("tenant_id", "site_id"))
                or type(row["max_deleted_id"]) is not int
                or row["max_deleted_id"] <= 0
                or type(row["updated_at"]) not in (int, float)
                or not (row["updated_at"] >= 0 and row["updated_at"] < float("inf"))
            ):
                raise ValueError("Central recovery-state watermark is invalid")
        return payload
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise CentralStorageError("Central recovery-state ledger is invalid or corrupt") from exc


def reconcile_recovery_state_from_path(
    database_path: str | Path,
    ledger_path: str | Path,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Monotonically merge a separately retained Central deletion/retention ledger."""
    target = Path(database_path).expanduser().resolve(strict=True)
    current_time = float(time.time() if now is None else now)
    if not (current_time >= 0 and current_time < float("inf")):
        raise CentralStorageError("Central recovery reconciliation requires a finite timestamp")
    payload = _load_central_recovery_state(ledger_path)
    connection = None
    try:
        connection = sqlite3.connect(str(target), timeout=5.0, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if not {"events", "device_tombstones", "event_retention_watermarks"} <= tables:
            raise CentralStorageError("restored database does not contain the supported Central recovery schema")
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if version != CentralStore.SCHEMA_VERSION:
            raise CentralStorageError("restored Central database schema version is unsupported")
        connection.execute("BEGIN IMMEDIATE")
        tombstones_reconciled = 0
        events_removed = 0
        for row in payload["device_tombstones"]:
            if row["expires_at"] <= current_time:
                continue
            events_removed += connection.execute(
                "DELETE FROM events WHERE tenant_id=? AND site_id=? AND device_id=?",
                (row["tenant_id"], row["site_id"], row["device_id"]),
            ).rowcount
            connection.execute("""
                INSERT INTO device_tombstones(
                    tenant_id, site_id, device_id, deleted_at, expires_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(tenant_id, site_id, device_id) DO UPDATE SET
                    deleted_at=MAX(device_tombstones.deleted_at, excluded.deleted_at),
                    expires_at=MAX(device_tombstones.expires_at, excluded.expires_at)
            """, (
                row["tenant_id"], row["site_id"], row["device_id"],
                row["deleted_at"], row["expires_at"],
            ))
            tombstones_reconciled += 1
        watermarks_reconciled = 0
        for row in payload["event_retention_watermarks"]:
            connection.execute("""
                INSERT INTO event_retention_watermarks(
                    tenant_id, site_id, max_deleted_id, updated_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(tenant_id, site_id) DO UPDATE SET
                    max_deleted_id=MAX(
                        event_retention_watermarks.max_deleted_id, excluded.max_deleted_id
                    ),
                    updated_at=MAX(event_retention_watermarks.updated_at, excluded.updated_at)
            """, (row["tenant_id"], row["site_id"], row["max_deleted_id"], row["updated_at"]))
            watermarks_reconciled += 1
        connection.commit()
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
        if integrity != "ok" or foreign_key_errors:
            raise CentralStorageError("reconciled Central database failed integrity or foreign-key validation")
        connection.execute("PRAGMA journal_mode=DELETE")
        return {
            "path": str(target),
            "tombstones_reconciled": tombstones_reconciled,
            "events_removed": events_removed,
            "watermarks_reconciled": watermarks_reconciled,
            "integrity": integrity,
            "sha256": _recovery_sha256(target),
        }
    except sqlite3.Error as exc:
        raise CentralStorageError("Central recovery-state reconciliation failed") from exc
    finally:
        if connection is not None:
            connection.close()
