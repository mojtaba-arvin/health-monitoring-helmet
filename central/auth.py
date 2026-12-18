"""Mutual-TLS peer identity helpers for the central service."""
from __future__ import annotations

import hashlib
import re


_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")


def certificate_fingerprint(certificate_der: bytes) -> str:
    if not isinstance(certificate_der, bytes) or not certificate_der:
        raise ValueError("a non-empty DER client certificate is required")
    return hashlib.sha256(certificate_der).hexdigest()


def validate_fingerprint(value: str) -> str:
    if not isinstance(value, str) or not _FINGERPRINT.fullmatch(value):
        raise ValueError("client certificate fingerprint must be lowercase SHA-256 hex")
    return value
