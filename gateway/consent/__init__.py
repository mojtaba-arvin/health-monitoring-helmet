"""Versioned consent contracts and fail-closed authorization."""

from .models import (
    CONSENT_POLICY_VERSION,
    CONSENT_PURPOSES,
    CONSENT_RECIPIENTS,
    CONSENT_SCHEMA_VERSION,
    ConsentDecision,
    ConsentPolicy,
    ConsentRecord,
    ConsentValidationError,
    new_consent_identifier,
    new_subject_reference,
)
from .registry import ConsentEnforcer, ConsentRegistry

__all__ = [
    "CONSENT_POLICY_VERSION",
    "CONSENT_PURPOSES",
    "CONSENT_RECIPIENTS",
    "CONSENT_SCHEMA_VERSION",
    "ConsentDecision",
    "ConsentEnforcer",
    "ConsentPolicy",
    "ConsentRecord",
    "ConsentRegistry",
    "ConsentValidationError",
    "new_consent_identifier",
    "new_subject_reference",
]
