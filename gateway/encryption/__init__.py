"""Managed-key envelope encryption for sensitive operational records."""

from .envelope import (
    EncryptedEnvelope,
    EncryptionError,
    KeyProvider,
    decrypt_payload,
    encrypt_payload,
    rewrap_envelope,
)
from .store import EncryptedRecordStore, StoreError, TombstonedRecordError

__all__ = [
    "EncryptedEnvelope",
    "EncryptedRecordStore",
    "EncryptionError",
    "KeyProvider",
    "StoreError",
    "TombstonedRecordError",
    "decrypt_payload",
    "encrypt_payload",
    "rewrap_envelope",
]
