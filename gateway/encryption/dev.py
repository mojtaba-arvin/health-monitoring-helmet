"""Explicit ephemeral key provider for local development and tests only."""

from __future__ import annotations

import os
import uuid

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.keywrap import aes_key_unwrap, aes_key_wrap
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .envelope import EncryptionError


class LocalDevelopmentKeyProvider:
    """Ephemeral local-only key provider; never use for production persistence."""

    wrap_algorithm = "AES-KW-HKDF-SHA256-v1"

    def __init__(self, *, enabled: bool, master_key: bytes | None = None) -> None:
        if enabled is not True:
            raise EncryptionError("local development keys require explicit enablement")
        if master_key is None:
            master_key = os.urandom(32)
        if not isinstance(master_key, bytes) or len(master_key) != 32:
            raise EncryptionError("local development master key must be 32 bytes")
        self._master_key = master_key
        self._key_id = f"local-dev:{uuid.uuid4()}"

    @property
    def active_key_id(self) -> str:
        return self._key_id

    def _wrapping_key(self, context: bytes) -> bytes:
        return HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"helmet-local-dev-wrap-v1",
            info=context,
        ).derive(self._master_key)

    def wrap_key(self, plaintext_key: bytes, *, key_id: str, context: bytes) -> bytes:
        if key_id != self._key_id or not isinstance(plaintext_key, bytes) or len(plaintext_key) != 32:
            raise EncryptionError("local development key reference is unavailable")
        try:
            return aes_key_wrap(self._wrapping_key(context), plaintext_key)
        except Exception:
            raise EncryptionError("local development key wrapping failed") from None

    def unwrap_key(
        self,
        wrapped_key: bytes,
        *,
        key_id: str,
        wrap_algorithm: str,
        context: bytes,
    ) -> bytes:
        if (
            key_id != self._key_id
            or wrap_algorithm != self.wrap_algorithm
            or not isinstance(wrapped_key, bytes)
        ):
            raise EncryptionError("local development key reference is unavailable")
        try:
            return aes_key_unwrap(self._wrapping_key(context), wrapped_key)
        except Exception:
            raise EncryptionError("local development key unwrapping failed") from None
