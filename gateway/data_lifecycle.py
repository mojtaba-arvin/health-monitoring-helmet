"""Privacy-aware operational export, bounded backups, and tombstone-safe restore."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import stat
import uuid
from pathlib import Path
from typing import Any

from .service import GatewayService
from .store import GatewayError, SQLiteStore

_EXPORT_ID = re.compile(r"^export-[a-f0-9]{32}$")
_OPAQUE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_EVENT_FIELDS = (
    "event_id", "device_id", "sequence", "device_timestamp_ms", "state",
    "fault_code", "source_class", "human_data", "received_at", "commit_marker_at",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_private(path: Path, payload: bytes, *, exclusive: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_WRONLY
    flags |= os.O_EXCL if exclusive else os.O_TRUNC
    descriptor = os.open(path, flags, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise


class DataLifecycleManager:
    """Manage tenant/device-scoped exports in a private local export directory."""

    def __init__(self, service: GatewayService, export_root: str | Path) -> None:
        self.service = service
        self.store: SQLiteStore = service.store
        root = Path(export_root).expanduser()
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if root.is_symlink() or not root.is_dir() or stat.S_IMODE(root.stat().st_mode) & 0o077:
            raise GatewayError("export root must be a real private directory")
        self.export_root = root.resolve()

    def _export_path(self, export_id: str) -> Path:
        if not isinstance(export_id, str) or not _EXPORT_ID.fullmatch(export_id):
            raise GatewayError("export identifier is invalid")
        path = (self.export_root / f"{export_id}.json").resolve()
        if path.parent != self.export_root:
            raise GatewayError("export path escaped the configured root")
        return path

    def _recorded_export_path(self, record: dict[str, Any]) -> Path:
        path = self._export_path(record["export_id"])
        if Path(record["destination"]).resolve() != path:
            raise GatewayError("export destination does not match the configured private root")
        return path

    def export_device(self, token: str, device_id: str) -> dict[str, Any]:
        principal = self.service.authenticate(
            token,
            role="privacy_operator",
            purpose="export_operational_metadata",
            device_id=device_id,
        )
        events = self.store.export_events(principal.tenant_id, device_id, max_events=10000)
        sanitized = []
        for event in events:
            if event.get("source_class") != "synthetic" or event.get("human_data") is not False:
                raise GatewayError("only synthetic non-human operational metadata may be exported")
            sanitized.append({key: event[key] for key in _EVENT_FIELDS if key in event})
        now = float(self.store._clock())
        expires_at = now + self.store.retention_seconds
        export_id = "export-" + uuid.uuid4().hex
        payload = {
            "schema_version": 1,
            "export_id": export_id,
            "tenant_id": principal.tenant_id,
            "device_id": device_id,
            "purpose": "export_operational_metadata",
            "data_class": "synthetic_operational_metadata",
            "exported_at": now,
            "expires_at": expires_at,
            "events": sanitized,
        }
        raw = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("ascii")
        path = self._export_path(export_id)
        _write_private(path, raw)
        try:
            self.store.record_export(
                export_id=export_id,
                tenant_id=principal.tenant_id,
                device_id=device_id,
                purpose="export_operational_metadata",
                destination=str(path),
                exported_at=now,
                expires_at=expires_at,
            )
            self.service.audit_writer.record(
                principal,
                action="data_export",
                resource_type="export",
                resource_id=export_id,
                purpose="export_operational_metadata",
                outcome="success",
            )
        except Exception:
            path.unlink(missing_ok=True)
            self.store.update_export_status(principal.tenant_id, export_id, "failed")
            raise
        return {
            "export_id": export_id,
            "device_id": device_id,
            "event_count": len(sanitized),
            "expires_at": expires_at,
            "status": "available",
            "path": str(path),
        }

    def delete_export(self, token: str, export_id: str) -> dict[str, Any]:
        principal = self.service.authenticate(
            token, role="privacy_operator", purpose="delete_operational_metadata"
        )
        record = self.store.get_export(principal.tenant_id, export_id)
        if record is None:
            raise PermissionError("access denied")
        principal = self.service.authenticate(
            token,
            role="privacy_operator",
            purpose="delete_operational_metadata",
            device_id=record["device_id"],
        )
        path = self._recorded_export_path(record)
        self.service.audit_writer.record(
            principal,
            action="export_delete",
            resource_type="export",
            resource_id=export_id,
            purpose="delete_operational_metadata",
            outcome="accepted",
        )
        path.unlink(missing_ok=True)
        self.store.update_export_status(principal.tenant_id, export_id, "deleted")
        self.service.audit_writer.record(
            principal,
            action="export_delete",
            resource_type="export",
            resource_id=export_id,
            purpose="delete_operational_metadata",
            outcome="tombstoned",
        )
        return {"export_id": export_id, "status": "deleted"}

    def expire_exports(self, tenant_id: str) -> dict[str, int]:
        """Delete expired managed files; call from the deployment's scheduled maintenance job."""
        if not isinstance(tenant_id, str) or not _OPAQUE_ID.fullmatch(tenant_id):
            raise GatewayError("export expiry requires one opaque tenant identifier")
        now = float(self.store._clock())
        removed = 0
        while True:
            batch = self.store.list_expired_exports(tenant_id, now=now, limit=1000)
            if not batch:
                break
            for record in batch:
                self.service.audit_writer.record_identity(
                    tenant_id=tenant_id,
                    actor_user_id="system-export-expirer",
                    actor_role="system",
                    action="export_delete",
                    resource_type="export",
                    resource_id=record["export_id"],
                    purpose="export_retention_expiry",
                    outcome="accepted",
                )
                self._recorded_export_path(record).unlink(missing_ok=True)
                self.store.update_export_status(tenant_id, record["export_id"], "expired")
                self.service.audit_writer.record_identity(
                    tenant_id=tenant_id,
                    actor_user_id="system-export-expirer",
                    actor_role="system",
                    action="export_delete",
                    resource_type="export",
                    resource_id=record["export_id"],
                    purpose="export_retention_expiry",
                    outcome="tombstoned",
                )
                removed += 1
        pruned = self.store.prune_export_metadata(now=now)
        return {"expired_exports_removed": removed, "export_metadata_pruned": pruned}


def create_backup(store: SQLiteStore, destination: str | Path) -> dict[str, Any]:
    """Create a consistent private SQLite backup using SQLite's online backup API."""
    target = Path(destination).expanduser()
    if target.resolve() == Path(store.path).resolve() or target.exists():
        raise GatewayError("backup destination must be a new file separate from the live database")
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    source = None
    backup = None
    try:
        source = sqlite3.connect(store.path, timeout=5.0)
        backup = sqlite3.connect(str(target), timeout=5.0)
        source.backup(backup)
        integrity = backup.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise GatewayError("SQLite backup integrity check failed")
        backup.close()
        backup = None
        source.close()
        source = None
        return {"path": str(target), "sha256": _sha256(target), "integrity": integrity}
    except Exception:
        if backup is not None:
            backup.close()
        if source is not None:
            source.close()
        target.unlink(missing_ok=True)
        raise


def export_deletion_ledger(store: SQLiteStore, destination: str | Path) -> dict[str, Any]:
    """Write the active pseudonymous tombstones separately from the database backup."""
    target = Path(destination).expanduser()
    if target.resolve() == Path(store.path).resolve() or target.exists():
        raise GatewayError("tombstone ledger destination must be a new separate file")
    tombstones = store.list_active_tombstones()
    payload = {"schema_version": 1, "tombstones": tombstones}
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")
    envelope = {
        "payload": payload,
        "sha256": hashlib.sha256(canonical).hexdigest(),
    }
    raw = json.dumps(envelope, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    _write_private(target, raw)
    return {"path": str(target), "sha256": _sha256(target), "tombstone_count": len(tombstones)}


def restore_backup(
    backup_path: str | Path,
    destination: str | Path,
    tombstone_ledger_path: str | Path,
    *,
    now: float,
    expected_backup_sha256: str,
) -> dict[str, Any]:
    """Restore into a new DB and reconcile an independently retained tombstone ledger."""
    backup = Path(backup_path).expanduser()
    ledger_path = Path(tombstone_ledger_path).expanduser()
    target = Path(destination).expanduser()
    if not backup.is_file() or not ledger_path.is_file():
        raise GatewayError("restore requires both a database backup and a separate tombstone ledger")
    if (
        not isinstance(expected_backup_sha256, str)
        or not re.fullmatch(r"[a-f0-9]{64}", expected_backup_sha256)
        or _sha256(backup) != expected_backup_sha256
    ):
        raise GatewayError("database backup checksum does not match the supplied manifest")
    if target.exists() or target.resolve() in {backup.resolve(), ledger_path.resolve()}:
        raise GatewayError("restore destination must be a new file separate from its sources")
    if type(now) not in (int, float) or not math.isfinite(now):
        raise GatewayError("restore requires a finite explicit reconciliation time")
    try:
        envelope = json.loads(ledger_path.read_text(encoding="ascii"))
        payload = envelope["payload"]
        canonical = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("ascii")
        if (
            not isinstance(envelope, dict)
            or not isinstance(payload, dict)
            or set(envelope) != {"payload", "sha256"}
            or set(payload) != {"schema_version", "tombstones"}
            or not isinstance(envelope["sha256"], str)
            or hashlib.sha256(canonical).hexdigest() != envelope["sha256"]
            or payload.get("schema_version") != 1
            or not isinstance(payload.get("tombstones"), list)
        ):
            raise ValueError("tombstone ledger checksum or schema is invalid")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise GatewayError("tombstone ledger is invalid or corrupt") from exc

    tombstones = payload["tombstones"]
    for row in tombstones:
        if (
            not isinstance(row, dict)
            or set(row) != {"tenant_id", "device_id", "deleted_at", "expires_at"}
            or not isinstance(row["tenant_id"], str) or not _OPAQUE_ID.fullmatch(row["tenant_id"])
            or not isinstance(row["device_id"], str) or not _OPAQUE_ID.fullmatch(row["device_id"])
            or type(row["deleted_at"]) not in (int, float)
            or type(row["expires_at"]) not in (int, float)
            or not math.isfinite(row["deleted_at"])
            or not math.isfinite(row["expires_at"])
            or row["expires_at"] <= row["deleted_at"]
        ):
            raise GatewayError("tombstone ledger contains an invalid scope or lifetime")

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.restore")
    descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    source = None
    restored = None
    try:
        source = sqlite3.connect(str(backup), timeout=5.0)
        restored = sqlite3.connect(str(temporary), timeout=5.0)
        source.backup(restored)
        restored.execute("PRAGMA foreign_keys=ON")
        tables = {
            row[0] for row in restored.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if not {"events", "device_cursors", "deletion_ledger"} <= tables:
            raise GatewayError("backup does not contain the supported Gateway lifecycle schema")
        restored.execute("BEGIN IMMEDIATE")
        if "export_ledger" in tables:
            restored.execute(
                "UPDATE export_ledger SET status='failed' WHERE status='available'"
            )
        reconciled = 0
        events_removed = 0
        for row in tombstones:
            if row["expires_at"] <= now:
                continue
            events_removed += restored.execute(
                "DELETE FROM events WHERE tenant_id=? AND device_id=?",
                (row["tenant_id"], row["device_id"]),
            ).rowcount
            restored.execute(
                "DELETE FROM device_cursors WHERE tenant_id=? AND device_id=?",
                (row["tenant_id"], row["device_id"]),
            )
            restored.execute("""
                INSERT INTO deletion_ledger(tenant_id, device_id, deleted_at, expires_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(tenant_id, device_id) DO UPDATE SET
                    deleted_at=MAX(deletion_ledger.deleted_at, excluded.deleted_at),
                    expires_at=MAX(deletion_ledger.expires_at, excluded.expires_at)
            """, (row["tenant_id"], row["device_id"], row["deleted_at"], row["expires_at"]))
            reconciled += 1
        restored.commit()
        integrity = restored.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_errors = restored.execute("PRAGMA foreign_key_check").fetchall()
        if integrity != "ok" or foreign_key_errors:
            raise GatewayError("restored database failed integrity or foreign-key validation")
        restored.execute("PRAGMA journal_mode=DELETE")
        restored.close()
        restored = None
        source.close()
        source = None
        os.replace(temporary, target)
        return {
            "path": str(target),
            "sha256": _sha256(target),
            "integrity": integrity,
            "tombstones_reconciled": reconciled,
            "events_removed": events_removed,
        }
    except Exception:
        if restored is not None:
            restored.close()
        if source is not None:
            source.close()
        temporary.unlink(missing_ok=True)
        Path(str(temporary) + "-wal").unlink(missing_ok=True)
        Path(str(temporary) + "-shm").unlink(missing_ok=True)
        raise
