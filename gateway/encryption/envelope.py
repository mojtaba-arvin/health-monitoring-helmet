"""Versioned envelope encryption with externally managed key wrapping."""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass, replace
from typing import Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


FORMAT_VERSION = 1
AAD_VERSION = 1
DATA_ALGORITHM = "AES-256-GCM"
DATA_KEY_BYTES = 32
NONCE_BYTES = 12
TAG_BYTES = 16


class EncryptionError(ValueError):
    """A safe, non-sensitive encryption or envelope validation failure."""


class KeyProvider(Protocol):
    """External key custody contract; KEKs never enter the record store."""

    @property
    def active_key_id(self) -> str:
        """Return the external reference for the active wrapping key."""

    @property
    def wrap_algorithm(self) -> str:
        """Return the stable identifier for this provider's wrapping operation."""

    def wrap_key(self, plaintext_key: bytes, *, key_id: str, context: bytes) -> bytes:
        """Wrap a data-encryption key without returning the KEK to the caller."""

    def unwrap_key(
        self,
        wrapped_key: bytes,
        *,
        key_id: str,
        wrap_algorithm: str,
        context: bytes,
    ) -> bytes:
        """Unwrap a data-encryption key using the referenced managed key."""


@dataclass(frozen=True)
class EncryptedEnvelope:
    """Persistable ciphertext plus an external key reference, never key material."""

    format_version: int
    aad_version: int
    algorithm: str
    wrap_algorithm: str
    key_id: str
    tenant_id: str
    record_id: str
    schema_version: int
    nonce: bytes
    wrapped_dek: bytes
    ciphertext: bytes

    def to_dict(self) -> dict[str, object]:
        return {
            "format_version": self.format_version,
            "aad_version": self.aad_version,
            "algorithm": self.algorithm,
            "wrap_algorithm": self.wrap_algorithm,
            "key_id": self.key_id,
            "tenant_id": self.tenant_id,
            "record_id": self.record_id,
            "schema_version": self.schema_version,
            "nonce": base64.b64encode(self.nonce).decode("ascii"),
            "wrapped_dek": base64.b64encode(self.wrapped_dek).decode("ascii"),
            "ciphertext": base64.b64encode(self.ciphertext).decode("ascii"),
        }

    @classmethod
    def from_dict(cls, value: object) -> "EncryptedEnvelope":
        expected = {
            "format_version",
            "aad_version",
            "algorithm",
            "wrap_algorithm",
            "key_id",
            "tenant_id",
            "record_id",
            "schema_version",
            "nonce",
            "wrapped_dek",
            "ciphertext",
        }
        if not isinstance(value, dict) or set(value) != expected:
            raise EncryptionError("encrypted envelope has an unknown or missing field")
        if (
            type(value["format_version"]) is not int
            or value["format_version"] != FORMAT_VERSION
            or type(value["aad_version"]) is not int
            or value["aad_version"] != AAD_VERSION
            or type(value["schema_version"]) is not int
            or value["schema_version"] <= 0
            or value["algorithm"] != DATA_ALGORITHM
        ):
            raise EncryptionError("encrypted envelope version or algorithm is unsupported")
        for field in ("wrap_algorithm", "key_id", "tenant_id", "record_id"):
            item = value[field]
            if not isinstance(item, str) or not item or len(item) > 512 or any(ord(c) < 32 for c in item):
                raise EncryptionError("encrypted envelope context is invalid")
        if any(not isinstance(value[field], str) for field in ("nonce", "wrapped_dek", "ciphertext")):
            raise EncryptionError("encrypted envelope encoding is invalid")
        try:
            nonce = base64.b64decode(value["nonce"], validate=True)
            wrapped_dek = base64.b64decode(value["wrapped_dek"], validate=True)
            ciphertext = base64.b64decode(value["ciphertext"], validate=True)
        except (ValueError, TypeError):
            raise EncryptionError("encrypted envelope encoding is invalid") from None
        if len(nonce) != NONCE_BYTES or len(wrapped_dek) < 16 or len(ciphertext) < TAG_BYTES:
            raise EncryptionError("encrypted envelope cryptographic fields have invalid lengths")
        return cls(
            format_version=value["format_version"],
            aad_version=value["aad_version"],
            algorithm=DATA_ALGORITHM,
            wrap_algorithm=value["wrap_algorithm"],
            key_id=value["key_id"],
            tenant_id=value["tenant_id"],
            record_id=value["record_id"],
            schema_version=value["schema_version"],
            nonce=nonce,
            wrapped_dek=wrapped_dek,
            ciphertext=ciphertext,
        )


def _validate_context(tenant_id: str, record_id: str, schema_version: int) -> None:
    for name, value in (("tenant_id", tenant_id), ("record_id", record_id)):
        if (
            not isinstance(value, str)
            or not value
            or len(value) > 256
            or any(ord(character) < 32 for character in value)
        ):
            raise EncryptionError(f"{name} must be a bounded opaque identifier")
    if type(schema_version) is not int or schema_version <= 0:
        raise EncryptionError("schema_version must be a positive integer")


def _aad(tenant_id: str, record_id: str, schema_version: int) -> bytes:
    _validate_context(tenant_id, record_id, schema_version)
    context = {
        "aad_version": AAD_VERSION,
        "format_version": FORMAT_VERSION,
        "record_id": record_id,
        "schema_version": schema_version,
        "tenant_id": tenant_id,
    }
    return json.dumps(context, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _validate_envelope(envelope: EncryptedEnvelope) -> None:
    if (
        envelope.format_version != FORMAT_VERSION
        or envelope.aad_version != AAD_VERSION
        or envelope.algorithm != DATA_ALGORITHM
    ):
        raise EncryptionError("encrypted envelope version or algorithm is unsupported")
    _validate_context(envelope.tenant_id, envelope.record_id, envelope.schema_version)
    for field in ("wrap_algorithm", "key_id"):
        value = getattr(envelope, field)
        if not isinstance(value, str) or not value or len(value) > 512:
            raise EncryptionError("encrypted envelope key reference is invalid")
    if (
        not isinstance(envelope.nonce, bytes)
        or not isinstance(envelope.wrapped_dek, bytes)
        or not isinstance(envelope.ciphertext, bytes)
        or len(envelope.nonce) != NONCE_BYTES
        or len(envelope.wrapped_dek) < 16
        or len(envelope.ciphertext) < TAG_BYTES
    ):
        raise EncryptionError("encrypted envelope cryptographic fields have invalid lengths")


def encrypt_payload(
    plaintext: bytes,
    *,
    tenant_id: str,
    record_id: str,
    schema_version: int,
    key_provider: KeyProvider,
) -> EncryptedEnvelope:
    """Encrypt one record with a fresh DEK and bind its opaque scope as AEAD data."""
    if not isinstance(plaintext, bytes):
        raise EncryptionError("plaintext must be bytes")
    context = _aad(tenant_id, record_id, schema_version)
    try:
        key_id = key_provider.active_key_id
        wrap_algorithm = key_provider.wrap_algorithm
    except Exception:
        raise EncryptionError("key provider configuration is unavailable") from None
    if (
        not isinstance(key_id, str)
        or not key_id
        or len(key_id) > 512
        or not isinstance(wrap_algorithm, str)
        or not wrap_algorithm
        or len(wrap_algorithm) > 512
    ):
        raise EncryptionError("key provider has no valid active key reference")
    dek = os.urandom(DATA_KEY_BYTES)
    nonce = os.urandom(NONCE_BYTES)
    try:
        wrapped = key_provider.wrap_key(dek, key_id=key_id, context=context)
        if not isinstance(wrapped, bytes) or len(wrapped) < 16:
            raise EncryptionError("key provider returned an invalid wrapped data key")
        ciphertext = AESGCM(dek).encrypt(nonce, plaintext, context)
    except EncryptionError:
        raise
    except Exception:
        raise EncryptionError("record encryption or key wrapping failed") from None
    return EncryptedEnvelope(
        format_version=FORMAT_VERSION,
        aad_version=AAD_VERSION,
        algorithm=DATA_ALGORITHM,
        wrap_algorithm=wrap_algorithm,
        key_id=key_id,
        tenant_id=tenant_id,
        record_id=record_id,
        schema_version=schema_version,
        nonce=nonce,
        wrapped_dek=wrapped,
        ciphertext=ciphertext,
    )


def decrypt_payload(envelope: EncryptedEnvelope, *, key_provider: KeyProvider) -> bytes:
    """Authenticate context and ciphertext; provider failures fail closed."""
    if not isinstance(envelope, EncryptedEnvelope):
        raise EncryptionError("encrypted envelope is required")
    _validate_envelope(envelope)
    context = _aad(envelope.tenant_id, envelope.record_id, envelope.schema_version)
    try:
        dek = key_provider.unwrap_key(
            envelope.wrapped_dek,
            key_id=envelope.key_id,
            wrap_algorithm=envelope.wrap_algorithm,
            context=context,
        )
        if not isinstance(dek, bytes) or len(dek) != DATA_KEY_BYTES:
            raise EncryptionError("key provider returned an invalid data key")
        return AESGCM(dek).decrypt(envelope.nonce, envelope.ciphertext, context)
    except InvalidTag:
        raise EncryptionError("record authentication failed") from None
    except EncryptionError:
        raise
    except Exception:
        raise EncryptionError("key unwrap or record decryption failed") from None


def rewrap_envelope(
    envelope: EncryptedEnvelope,
    *,
    old_key_provider: KeyProvider,
    new_key_provider: KeyProvider,
) -> EncryptedEnvelope:
    """Rotate the external wrapping key without decrypting or changing the payload."""
    if not isinstance(envelope, EncryptedEnvelope):
        raise EncryptionError("encrypted envelope is required")
    _validate_envelope(envelope)
    context = _aad(envelope.tenant_id, envelope.record_id, envelope.schema_version)
    try:
        dek = old_key_provider.unwrap_key(
            envelope.wrapped_dek,
            key_id=envelope.key_id,
            wrap_algorithm=envelope.wrap_algorithm,
            context=context,
        )
        if not isinstance(dek, bytes) or len(dek) != DATA_KEY_BYTES:
            raise EncryptionError("old key provider returned an invalid data key")
        new_key_id = new_key_provider.active_key_id
        new_wrap_algorithm = new_key_provider.wrap_algorithm
        if (
            not isinstance(new_key_id, str)
            or not new_key_id
            or len(new_key_id) > 512
            or not isinstance(new_wrap_algorithm, str)
            or not new_wrap_algorithm
            or len(new_wrap_algorithm) > 512
        ):
            raise EncryptionError("new key provider has no valid active key reference")
        wrapped = new_key_provider.wrap_key(dek, key_id=new_key_id, context=context)
        if not isinstance(wrapped, bytes) or len(wrapped) < 16:
            raise EncryptionError("new key provider returned an invalid wrapped data key")
        return replace(
            envelope,
            key_id=new_key_id,
            wrap_algorithm=new_wrap_algorithm,
            wrapped_dek=wrapped,
        )
    except EncryptionError:
        raise
    except Exception:
        raise EncryptionError("data-key rewrapping failed") from None
