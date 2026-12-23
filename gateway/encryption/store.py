"""SQLite record store that persists encrypted envelopes and deletion tombstones."""

from __future__ import annotations

import json
import math
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from .envelope import (
    EncryptedEnvelope,
    EncryptionError,
    KeyProvider,
    decrypt_payload,
    encrypt_payload,
    rewrap_envelope,
)


class StoreError(ValueError):
    """A safe encrypted-record store failure."""


class TombstonedRecordError(StoreError):
    """A deleted record identity cannot be recreated or restored."""


class EncryptedRecordStore:
    """Reference SQLite store; payloads are encrypted before they reach SQLite."""

    BACKUP_FORMAT_VERSION = 1

    def __init__(self, path: str | Path, *, key_provider: KeyProvider, clock=time.time) -> None:
        self.path = str(path)
        if self.path == ":memory:":
            raise StoreError("use a file-backed SQLite path so each operation shares durable state")
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._key_provider = key_provider
        self._clock = clock
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA secure_delete=ON")
        return db

    def _now(self) -> float:
        value = float(self._clock())
        if not math.isfinite(value) or value < 0:
            raise StoreError("store clock must return a finite non-negative timestamp")
        return value

    def _initialize(self) -> None:
        with closing(self._connect()) as db:
            if self.path != ":memory:":
                mode = db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
                if str(mode).lower() != "wal":
                    raise StoreError("SQLite refused WAL journal mode")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS encrypted_records (
                    tenant_id TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    schema_version INTEGER NOT NULL CHECK(schema_version > 0),
                    envelope_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, record_id)
                );
                CREATE TABLE IF NOT EXISTS encrypted_record_tombstones (
                    deletion_sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    tenant_id TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    deleted_at REAL NOT NULL,
                    UNIQUE (tenant_id, record_id)
                );
                """
            )

    @staticmethod
    def _canonical_json(value: Any) -> str:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)

    @staticmethod
    def _validate_identifier(value: object, field: str) -> str:
        if (
            not isinstance(value, str)
            or not value
            or len(value) > 256
            or any(ord(character) < 32 for character in value)
        ):
            raise StoreError(f"{field} must be a bounded opaque identifier")
        return value

    def put(
        self,
        *,
        tenant_id: str,
        record_id: str,
        schema_version: int,
        plaintext: bytes,
    ) -> None:
        self._validate_identifier(tenant_id, "tenant_id")
        self._validate_identifier(record_id, "record_id")
        envelope = encrypt_payload(
            plaintext,
            tenant_id=tenant_id,
            record_id=record_id,
            schema_version=schema_version,
            key_provider=self._key_provider,
        )
        encoded = self._canonical_json(envelope.to_dict())
        now = self._now()
        with closing(self._connect()) as db:
            try:
                db.execute("BEGIN IMMEDIATE")
                tombstone = db.execute(
                    "SELECT 1 FROM encrypted_record_tombstones WHERE tenant_id=? AND record_id=?",
                    (tenant_id, record_id),
                ).fetchone()
                if tombstone:
                    raise TombstonedRecordError("deleted record identity cannot be reused")
                db.execute(
                    """
                    INSERT INTO encrypted_records
                        (tenant_id, record_id, schema_version, envelope_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(tenant_id, record_id) DO UPDATE SET
                        schema_version=excluded.schema_version,
                        envelope_json=excluded.envelope_json,
                        updated_at=excluded.updated_at
                    """,
                    (tenant_id, record_id, schema_version, encoded, now, now),
                )
                db.commit()
            except Exception:
                db.rollback()
                raise

    def get(self, *, tenant_id: str, record_id: str) -> bytes | None:
        self._validate_identifier(tenant_id, "tenant_id")
        self._validate_identifier(record_id, "record_id")
        with closing(self._connect()) as db:
            tombstone = db.execute(
                "SELECT 1 FROM encrypted_record_tombstones WHERE tenant_id=? AND record_id=?",
                (tenant_id, record_id),
            ).fetchone()
            if tombstone:
                return None
            row = db.execute(
                """
                SELECT schema_version, envelope_json FROM encrypted_records
                WHERE tenant_id=? AND record_id=?
                """,
                (tenant_id, record_id),
            ).fetchone()
        if row is None:
            return None
        try:
            envelope = EncryptedEnvelope.from_dict(json.loads(row["envelope_json"]))
        except (json.JSONDecodeError, EncryptionError):
            raise StoreError("stored encrypted record is malformed") from None
        if (
            envelope.tenant_id != tenant_id
            or envelope.record_id != record_id
            or envelope.schema_version != row["schema_version"]
        ):
            raise StoreError("stored encrypted record context does not match its index")
        return decrypt_payload(envelope, key_provider=self._key_provider)

    def get_envelope(self, *, tenant_id: str, record_id: str) -> EncryptedEnvelope | None:
        """Return ciphertext metadata for rotation/inspection; never returns plaintext keys."""
        self._validate_identifier(tenant_id, "tenant_id")
        self._validate_identifier(record_id, "record_id")
        with closing(self._connect()) as db:
            row = db.execute(
                """
                SELECT tenant_id, record_id, schema_version, envelope_json
                FROM encrypted_records WHERE tenant_id=? AND record_id=?
                """,
                (tenant_id, record_id),
            ).fetchone()
        if row is None:
            return None
        try:
            envelope = EncryptedEnvelope.from_dict(json.loads(row["envelope_json"]))
        except (json.JSONDecodeError, EncryptionError):
            raise StoreError("stored encrypted record is malformed") from None
        if (
            envelope.tenant_id != row["tenant_id"]
            or envelope.record_id != row["record_id"]
            or envelope.schema_version != row["schema_version"]
        ):
            raise StoreError("stored encrypted record context does not match its index")
        return envelope

    def delete(self, *, tenant_id: str, record_id: str) -> bool:
        self._validate_identifier(tenant_id, "tenant_id")
        self._validate_identifier(record_id, "record_id")
        with closing(self._connect()) as db:
            try:
                db.execute("BEGIN IMMEDIATE")
                cursor = db.execute(
                    "DELETE FROM encrypted_records WHERE tenant_id=? AND record_id=?",
                    (tenant_id, record_id),
                )
                db.execute(
                    """
                    INSERT INTO encrypted_record_tombstones (tenant_id, record_id, deleted_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(tenant_id, record_id) DO NOTHING
                    """,
                    (tenant_id, record_id, self._now()),
                )
                db.commit()
                return cursor.rowcount > 0
            except Exception:
                db.rollback()
                raise

    def export_backup(self) -> bytes:
        """Export ciphertext envelopes and minimal tombstones, never keys or plaintext."""
        with closing(self._connect()) as db:
            records = [
                json.loads(row["envelope_json"])
                for row in db.execute(
                    """
                    SELECT envelope_json FROM encrypted_records
                    ORDER BY tenant_id, record_id
                    """
                ).fetchall()
            ]
            tombstones = [
                {
                    "deletion_sequence": row["deletion_sequence"],
                    "tenant_id": row["tenant_id"],
                    "record_id": row["record_id"],
                    "deleted_at": row["deleted_at"],
                }
                for row in db.execute(
                    """
                    SELECT deletion_sequence, tenant_id, record_id, deleted_at
                    FROM encrypted_record_tombstones
                    ORDER BY deletion_sequence
                    """
                ).fetchall()
            ]
        payload = {
            "format_version": self.BACKUP_FORMAT_VERSION,
            "records": records,
            "tombstones": tombstones,
        }
        return self._canonical_json(payload).encode("utf-8")

    def restore_backup(self, backup: bytes) -> int:
        """Merge a backup, applying tombstones before records to prevent resurrection."""
        if not isinstance(backup, bytes):
            raise StoreError("backup must be bytes")
        try:
            payload = json.loads(backup.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise StoreError("backup format is invalid") from None
        if (
            not isinstance(payload, dict)
            or set(payload) != {"format_version", "records", "tombstones"}
            or type(payload["format_version"]) is not int
            or payload["format_version"] != self.BACKUP_FORMAT_VERSION
            or not isinstance(payload["records"], list)
            or not isinstance(payload["tombstones"], list)
        ):
            raise StoreError("backup version or structure is unsupported")

        parsed_records: list[EncryptedEnvelope] = []
        for item in payload["records"]:
            envelope = EncryptedEnvelope.from_dict(item)
            parsed_records.append(envelope)
        parsed_tombstones: list[tuple[int, str, str, float]] = []
        for item in payload["tombstones"]:
            if not isinstance(item, dict) or set(item) != {
                "deletion_sequence", "tenant_id", "record_id", "deleted_at"
            }:
                raise StoreError("backup tombstone is malformed")
            sequence = item["deletion_sequence"]
            deleted_at = item["deleted_at"]
            if (
                type(sequence) is not int
                or sequence <= 0
                or type(deleted_at) not in (int, float)
                or not math.isfinite(float(deleted_at))
                or float(deleted_at) < 0
            ):
                raise StoreError("backup tombstone metadata is invalid")
            tenant_id = self._validate_identifier(item["tenant_id"], "tenant_id")
            record_id = self._validate_identifier(item["record_id"], "record_id")
            parsed_tombstones.append((sequence, tenant_id, record_id, float(deleted_at)))

        restored = 0
        with closing(self._connect()) as db:
            try:
                db.execute("BEGIN IMMEDIATE")
                for _, tenant_id, record_id, deleted_at in sorted(parsed_tombstones):
                    db.execute(
                        """
                        INSERT INTO encrypted_record_tombstones (tenant_id, record_id, deleted_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(tenant_id, record_id) DO NOTHING
                        """,
                        (tenant_id, record_id, deleted_at),
                    )
                    db.execute(
                        "DELETE FROM encrypted_records WHERE tenant_id=? AND record_id=?",
                        (tenant_id, record_id),
                    )
                for envelope in parsed_records:
                    tombstone = db.execute(
                        """
                        SELECT 1 FROM encrypted_record_tombstones
                        WHERE tenant_id=? AND record_id=?
                        """,
                        (envelope.tenant_id, envelope.record_id),
                    ).fetchone()
                    if tombstone:
                        continue
                    now = float(self._clock())
                    cursor = db.execute(
                        """
                        INSERT OR IGNORE INTO encrypted_records
                            (tenant_id, record_id, schema_version, envelope_json, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            envelope.tenant_id,
                            envelope.record_id,
                            envelope.schema_version,
                            self._canonical_json(envelope.to_dict()),
                            now,
                            now,
                        ),
                    )
                    restored += cursor.rowcount
                db.commit()
            except Exception:
                db.rollback()
                raise
        return restored

    def rewrap_all(self, new_key_provider: KeyProvider) -> int:
        """Rewrap every DEK atomically; payload ciphertext and data nonces remain unchanged."""
        with closing(self._connect()) as db:
            try:
                db.execute("BEGIN IMMEDIATE")
                rows = db.execute(
                    """
                    SELECT tenant_id, record_id, envelope_json FROM encrypted_records
                    ORDER BY tenant_id, record_id
                    """
                ).fetchall()
                updated = 0
                for row in rows:
                    try:
                        envelope = EncryptedEnvelope.from_dict(json.loads(row["envelope_json"]))
                    except (json.JSONDecodeError, EncryptionError):
                        raise StoreError("stored encrypted record is malformed") from None
                    if envelope.tenant_id != row["tenant_id"] or envelope.record_id != row["record_id"]:
                        raise StoreError("stored encrypted record context does not match its index")
                    rotated = rewrap_envelope(
                        envelope,
                        old_key_provider=self._key_provider,
                        new_key_provider=new_key_provider,
                    )
                    db.execute(
                        """
                        UPDATE encrypted_records SET envelope_json=?, updated_at=?
                        WHERE tenant_id=? AND record_id=?
                        """,
                        (
                            self._canonical_json(rotated.to_dict()),
                            self._now(),
                            row["tenant_id"],
                            row["record_id"],
                        ),
                    )
                    updated += 1
                db.commit()
            except Exception:
                db.rollback()
                raise
        self._key_provider = new_key_provider
        return updated
