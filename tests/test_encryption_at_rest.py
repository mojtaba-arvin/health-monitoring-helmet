from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.keywrap import aes_key_unwrap, aes_key_wrap
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from gateway.encryption import (
    EncryptedEnvelope,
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


def test_sensitive_store_pages_are_encrypted_with_managed_key_reference(tmp_path: Path) -> None:
    path = tmp_path / "sensitive.sqlite3"
    provider = _provider("kms:tenant-data-key-2026-01", 0x31)
    plaintext = b"synthetic-private-operational-record"
    store = EncryptedRecordStore(path, key_provider=provider)

    store.put(
        tenant_id="tenant:opaque-01",
        record_id="record:opaque-01",
        schema_version=1,
        plaintext=plaintext,
    )

    assert store.get(tenant_id="tenant:opaque-01", record_id="record:opaque-01") == plaintext
    envelope = store.get_envelope(tenant_id="tenant:opaque-01", record_id="record:opaque-01")
    assert envelope is not None
    assert envelope.key_id == "kms:tenant-data-key-2026-01"
    assert envelope.ciphertext != plaintext

    raw_database = _sqlite_bytes(path)
    backup = store.export_backup()
    key_material = bytes([0x31]) * 32
    assert plaintext not in raw_database
    assert key_material not in raw_database
    assert plaintext not in backup
    assert key_material not in backup
    assert b"kms:tenant-data-key-2026-01" in backup


def test_key_rotation_and_recovery_preserve_authorized_data_access(tmp_path: Path) -> None:
    path = tmp_path / "rotation.sqlite3"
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
    assert before is not None

    assert store.rewrap_all(bridge) == 1
    after = store.get_envelope(tenant_id="tenant-a", record_id="record-a")
    assert after is not None
    assert after.key_id == "kms:new-key"
    assert after.ciphertext == before.ciphertext
    assert after.nonce == before.nonce
    assert store.get(tenant_id="tenant-a", record_id="record-a") == plaintext

    backup = store.export_backup()
    restored = EncryptedRecordStore(tmp_path / "restored.sqlite3", key_provider=new_only)
    assert restored.restore_backup(backup) == 1
    assert restored.get(tenant_id="tenant-a", record_id="record-a") == plaintext


def test_plaintext_secrets_and_keys_never_enter_repo_logs_or_backup_manifests(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "redaction.sqlite3"
    key = bytes([0x63]) * 32
    plaintext = b"DO_NOT_LOG_SYNTHETIC_SECRET_PAYLOAD"
    store = EncryptedRecordStore(path, key_provider=_provider("kms:redaction-key", 0x63))
    store.put(tenant_id="tenant-a", record_id="record-secret", schema_version=1, plaintext=plaintext)
    backup = store.export_backup()

    assert plaintext not in backup
    assert key not in backup
    assert plaintext not in _sqlite_bytes(path)
    assert key not in _sqlite_bytes(path)
    assert "DO_NOT_LOG_SYNTHETIC_SECRET_PAYLOAD" not in caplog.text
    assert key.hex() not in caplog.text


def test_local_development_uses_nonproduction_test_keys() -> None:
    with pytest.raises(EncryptionError):
        LocalDevelopmentKeyProvider(enabled=False)

    provider = LocalDevelopmentKeyProvider(enabled=True)
    assert provider.active_key_id.startswith("local-dev:")
    assert provider.active_key_id != "production"
    envelope = encrypt_payload(
        b"synthetic-local-fixture",
        tenant_id="tenant-local",
        record_id="record-local",
        schema_version=1,
        key_provider=provider,
    )
    assert decrypt_payload(envelope, key_provider=provider) == b"synthetic-local-fixture"


def test_erasure_and_backup_restore_semantics_remain_consistent(tmp_path: Path) -> None:
    provider = _provider("kms:erase-key", 0x74)
    source = EncryptedRecordStore(tmp_path / "source.sqlite3", key_provider=provider)
    source.put(
        tenant_id="tenant-a",
        record_id="record-to-delete",
        schema_version=1,
        plaintext=b"synthetic-record-to-delete",
    )
    pre_delete_backup = source.export_backup()

    assert source.delete(tenant_id="tenant-a", record_id="record-to-delete") is True
    assert source.delete(tenant_id="tenant-a", record_id="record-to-delete") is False
    assert source.get(tenant_id="tenant-a", record_id="record-to-delete") is None
    deletion_backup = source.export_backup()

    restored = EncryptedRecordStore(tmp_path / "restored-with-deletion.sqlite3", key_provider=provider)
    assert restored.restore_backup(pre_delete_backup) == 1
    assert restored.get(tenant_id="tenant-a", record_id="record-to-delete") is not None
    assert restored.restore_backup(deletion_backup) == 0
    assert restored.get(tenant_id="tenant-a", record_id="record-to-delete") is None

    with closing(sqlite3.connect(restored.path)) as db:
        tombstone_rows = db.execute(
            "SELECT tenant_id, record_id FROM encrypted_record_tombstones"
        ).fetchall()
    assert tombstone_rows == [("tenant-a", "record-to-delete")]


def test_envelope_rejects_unknown_fields_and_context_tampering() -> None:
    provider = _provider("kms:test-key", 0x25)
    envelope = encrypt_payload(
        b"synthetic-context-bound-record",
        tenant_id="tenant-a",
        record_id="record-a",
        schema_version=1,
        key_provider=provider,
    )
    encoded = envelope.to_dict()
    with pytest.raises(EncryptionError):
        EncryptedEnvelope.from_dict({**encoded, "unknown": "ignored-is-not-safe"})

    tampered = EncryptedEnvelope(
        **{
            **envelope.__dict__,
            "tenant_id": "tenant-b",
        }
    )
    with pytest.raises(EncryptionError):
        decrypt_payload(tampered, key_provider=provider)
