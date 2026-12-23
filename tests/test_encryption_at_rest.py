from __future__ import annotations

import io
import logging
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.keywrap import aes_key_unwrap, aes_key_wrap
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from gateway.encryption import (
    EncryptedRecordStore,
    EncryptionError,
    decrypt_payload,
    encrypt_payload,
)
from gateway.encryption.dev import LocalDevelopmentKeyProvider


class StaticKeyProvider:
    wrap_algorithm = "TEST-AES-KW-HKDF-SHA256-v1"

    def __init__(self, keys: dict[str, bytes], active_key_id: str) -> None:
        self._keys = keys
        self._active_key_id = active_key_id

    @property
    def active_key_id(self) -> str:
        return self._active_key_id

    def _wrapping_key(self, key_id: str, context: bytes) -> bytes:
        try:
            master = self._keys[key_id]
        except KeyError:
            raise EncryptionError("test key reference unavailable") from None
        return HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"helmet-test-wrap-v1",
            info=context,
        ).derive(master)

    def wrap_key(self, plaintext_key: bytes, *, key_id: str, context: bytes) -> bytes:
        return aes_key_wrap(self._wrapping_key(key_id, context), plaintext_key)

    def unwrap_key(
        self,
        wrapped_key: bytes,
        *,
        key_id: str,
        wrap_algorithm: str,
        context: bytes,
    ) -> bytes:
        if wrap_algorithm != self.wrap_algorithm:
            raise EncryptionError("test wrapping algorithm mismatch")
        return aes_key_unwrap(self._wrapping_key(key_id, context), wrapped_key)


def _provider(key_id: str, key_byte: int) -> StaticKeyProvider:
    return StaticKeyProvider({key_id: bytes([key_byte]) * 32}, key_id)


def _sqlite_bytes(path: Path) -> bytes:
    parts = []
    for candidate in (path, Path(f"{path}-wal"), Path(f"{path}-shm")):
        if candidate.exists():
            parts.append(candidate.read_bytes())
    return b"".join(parts)


class EncryptionAtRestTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary_directory.cleanup)
        self.root = Path(self._temporary_directory.name)

    def _path(self, name: str) -> Path:
        return self.root / name

    def test_sensitive_store_pages_are_encrypted_with_managed_key_reference(self) -> None:
        path = self._path("sensitive.sqlite3")
        provider = _provider("kms:tenant-data-key-2026-01", 0x31)
        plaintext = b"synthetic-private-operational-record"
        store = EncryptedRecordStore(path, key_provider=provider)

        store.put(
            tenant_id="tenant:opaque-01",
            record_id="record:opaque-01",
            schema_version=1,
            plaintext=plaintext,
        )

        self.assertEqual(
            store.get(tenant_id="tenant:opaque-01", record_id="record:opaque-01"),
            plaintext,
        )
        envelope = store.get_envelope(tenant_id="tenant:opaque-01", record_id="record:opaque-01")
        self.assertIsNotNone(envelope)
        assert envelope is not None
        self.assertEqual(envelope.key_id, "kms:tenant-data-key-2026-01")
        self.assertNotEqual(envelope.ciphertext, plaintext)

        raw_database = _sqlite_bytes(path)
        backup = store.export_backup()
        key_material = bytes([0x31]) * 32
        self.assertNotIn(plaintext, raw_database)
        self.assertNotIn(key_material, raw_database)
        self.assertNotIn(plaintext, backup)
        self.assertNotIn(key_material, backup)
        self.assertIn(b"kms:tenant-data-key-2026-01", backup)

    def test_key_rotation_and_recovery_preserve_authorized_data_access(self) -> None:
        path = self._path("rotation.sqlite3")
        old = _provider("kms:old-key", 0x41)
        bridge = StaticKeyProvider(
            {"kms:old-key": bytes([0x41]) * 32, "kms:new-key": bytes([0x52]) * 32},
            "kms:new-key",
        )
        new_only = _provider("kms:new-key", 0x52)
        plaintext = b"synthetic-record-for-key-rotation"
        store = EncryptedRecordStore(path, key_provider=old)
        store.put(tenant_id="tenant-a", record_id="record-a", schema_version=2, plaintext=plaintext)
        before = store.get_envelope(tenant_id="tenant-a", record_id="record-a")
        self.assertIsNotNone(before)
        assert before is not None

        self.assertEqual(store.rewrap_all(bridge), 1)
        after = store.get_envelope(tenant_id="tenant-a", record_id="record-a")
        self.assertIsNotNone(after)
        assert after is not None
        self.assertEqual(after.key_id, "kms:new-key")
        self.assertEqual(after.ciphertext, before.ciphertext)
        self.assertEqual(after.nonce, before.nonce)
        self.assertEqual(store.get(tenant_id="tenant-a", record_id="record-a"), plaintext)

        backup = store.export_backup()
        restored = EncryptedRecordStore(self._path("restored.sqlite3"), key_provider=new_only)
        self.assertEqual(restored.restore_backup(backup), 1)
        self.assertEqual(restored.get(tenant_id="tenant-a", record_id="record-a"), plaintext)

    def test_plaintext_secrets_and_keys_never_enter_repo_logs_or_backup_manifests(self) -> None:
        path = self._path("redaction.sqlite3")
        key = bytes([0x63]) * 32
        plaintext = b"DO_NOT_LOG_SYNTHETIC_SECRET_PAYLOAD"
        store = EncryptedRecordStore(path, key_provider=_provider("kms:redaction-key", 0x63))
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("gateway.encryption")
        previous_level = logger.level
        logger.setLevel(logging.DEBUG)
        logger.addHandler(handler)
        try:
            store.put(
                tenant_id="tenant-a",
                record_id="record-secret",
                schema_version=1,
                plaintext=plaintext,
            )
            backup = store.export_backup()
        finally:
            logger.removeHandler(handler)
            logger.setLevel(previous_level)
            handler.close()

        logs = stream.getvalue()
        self.assertNotIn(plaintext, backup)
        self.assertNotIn(key, backup)
        self.assertNotIn(plaintext, _sqlite_bytes(path))
        self.assertNotIn(key, _sqlite_bytes(path))
        self.assertNotIn("DO_NOT_LOG_SYNTHETIC_SECRET_PAYLOAD", logs)
        self.assertNotIn(key.hex(), logs)

    def test_local_development_uses_nonproduction_test_keys(self) -> None:
        with self.assertRaises(EncryptionError):
            LocalDevelopmentKeyProvider(enabled=False)

        provider = LocalDevelopmentKeyProvider(enabled=True)
        self.assertTrue(provider.active_key_id.startswith("local-dev:"))
        self.assertNotEqual(provider.active_key_id, "production")
        envelope = encrypt_payload(
            b"synthetic-local-fixture",
            tenant_id="tenant-local",
            record_id="record-local",
            schema_version=1,
            key_provider=provider,
        )
        self.assertEqual(decrypt_payload(envelope, key_provider=provider), b"synthetic-local-fixture")

    def test_erasure_and_backup_restore_semantics_remain_consistent(self) -> None:
        provider = _provider("kms:erase-key", 0x74)
        source = EncryptedRecordStore(self._path("source.sqlite3"), key_provider=provider)
        source.put(
            tenant_id="tenant-a",
            record_id="record-to-delete",
            schema_version=1,
            plaintext=b"synthetic-record-to-delete",
        )
        pre_delete_backup = source.export_backup()

        self.assertTrue(source.delete(tenant_id="tenant-a", record_id="record-to-delete"))
        self.assertFalse(source.delete(tenant_id="tenant-a", record_id="record-to-delete"))
        self.assertIsNone(source.get(tenant_id="tenant-a", record_id="record-to-delete"))
        deletion_backup = source.export_backup()

        restored = EncryptedRecordStore(
            self._path("restored-with-deletion.sqlite3"),
            key_provider=provider,
        )
        self.assertEqual(restored.restore_backup(pre_delete_backup), 1)
        self.assertIsNotNone(restored.get(tenant_id="tenant-a", record_id="record-to-delete"))
        self.assertEqual(restored.restore_backup(deletion_backup), 0)
        self.assertIsNone(restored.get(tenant_id="tenant-a", record_id="record-to-delete"))

        with closing(sqlite3.connect(restored.path)) as db:
            tombstone_rows = db.execute(
                "SELECT tenant_id, record_id FROM encrypted_record_tombstones"
            ).fetchall()
        self.assertEqual(tombstone_rows, [("tenant-a", "record-to-delete")])

    def test_envelope_rejects_unknown_fields_and_context_tampering(self) -> None:
        provider = _provider("kms:test-key", 0x25)
        envelope = encrypt_payload(
            b"synthetic-context-bound-record",
            tenant_id="tenant-a",
            record_id="record-a",
            schema_version=1,
            key_provider=provider,
        )
        with self.assertRaises(EncryptionError):
            type(envelope).from_dict({**envelope.to_dict(), "unknown": "ignored-is-not-safe"})

        tampered = replace(envelope, tenant_id="tenant-b")
        with self.assertRaises(EncryptionError):
            decrypt_payload(tampered, key_provider=provider)


if __name__ == "__main__":
    unittest.main()
