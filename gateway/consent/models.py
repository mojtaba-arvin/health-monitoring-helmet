"""Versioned, fail-closed consent contracts; no participant payloads are represented."""
from __future__ import annotations

import math
import re
import secrets
from dataclasses import dataclass
from typing import Any, Mapping

CONSENT_SCHEMA_VERSION = 1
CONSENT_POLICY_VERSION = "consent-policy-v1"
CONSENT_PURPOSES = frozenset({
    "worker_safety_alerts",
    "optional_diagnostics",
    "human_health_measurement",
    "research_human_data",
    "location_sharing",
})
CONSENT_RECIPIENTS = frozenset({
    "gateway",
    "central",
    "worker-app",
    "research-environment",
})
DATA_CLASSES = frozenset({
    "operational_alert",
    "operational_metadata",
    "optional_diagnostics",
    "raw_sensor_payload",
    "human_health_measurement",
    "research_human_data",
})
SAFE_REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
SUBJECT_REFERENCE = re.compile(r"^subj_[a-f0-9]{64}$")
CONSENT_IDENTIFIER = re.compile(r"^consent_[a-f0-9]{32}$")


class ConsentValidationError(ValueError):
    """A consent contract contains an invalid, ambiguous, or unsupported value."""


def new_subject_reference() -> str:
    """Create an opaque random reference; never derive it from a direct identifier."""
    return "subj_" + secrets.token_hex(32)


def new_consent_identifier() -> str:
    return "consent_" + secrets.token_hex(16)


def _timestamp(value: Any, field: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(float(value)):
        raise ConsentValidationError(f"{field} must be a finite Unix timestamp")
    return float(value)


@dataclass(frozen=True)
class ConsentRecord:
    schema_version: int
    consent_id: str
    policy_version: str
    consent_text_version: str
    subject_ref: str
    purpose: str
    scope: tuple[str, ...]
    recipients: tuple[str, ...]
    effective_at: float
    expires_at: float
    revoked_at: float | None = None

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ConsentRecord":
        if not isinstance(value, Mapping):
            raise ConsentValidationError("consent record must be an object")
        expected = {
            "schema_version", "consent_id", "policy_version", "consent_text_version",
            "subject_ref", "purpose", "scope", "recipients", "effective_at",
            "expires_at", "revoked_at",
        }
        if set(value) != expected:
            raise ConsentValidationError("consent record has unknown or missing fields")
        if (
            type(value["schema_version"]) is not int
            or value["schema_version"] != CONSENT_SCHEMA_VERSION
        ):
            raise ConsentValidationError("consent schema version is unsupported")
        consent_id = value["consent_id"]
        subject_ref = value["subject_ref"]
        if not isinstance(consent_id, str) or not CONSENT_IDENTIFIER.fullmatch(consent_id):
            raise ConsentValidationError("consent_id must be an opaque generated identifier")
        if not isinstance(subject_ref, str) or not SUBJECT_REFERENCE.fullmatch(subject_ref):
            raise ConsentValidationError("subject_ref must be a random pseudonymous reference")
        for field in ("policy_version", "consent_text_version"):
            if not isinstance(value[field], str) or not SAFE_REFERENCE.fullmatch(value[field]):
                raise ConsentValidationError(f"{field} must be a bounded version identifier")
        purpose = value["purpose"]
        if not isinstance(purpose, str) or purpose not in CONSENT_PURPOSES:
            raise ConsentValidationError("consent purpose is not allow-listed")
        scope = value["scope"]
        recipients = value["recipients"]
        if (
            not isinstance(scope, list) or not scope
            or any(
                not isinstance(item, str) or not SAFE_REFERENCE.fullmatch(item)
                for item in scope
            )
            or len(set(scope)) != len(scope)
        ):
            raise ConsentValidationError(
                "scope must be a non-empty list of unique opaque references"
            )
        if (
            not isinstance(recipients, list) or not recipients
            or any(
                not isinstance(item, str) or item not in CONSENT_RECIPIENTS
                for item in recipients
            )
            or len(set(recipients)) != len(recipients)
        ):
            raise ConsentValidationError(
                "recipients must be a non-empty list of unique allow-listed services"
            )
        effective_at = _timestamp(value["effective_at"], "effective_at")
        expires_at = _timestamp(value["expires_at"], "expires_at")
        if expires_at <= effective_at:
            raise ConsentValidationError("expires_at must be later than effective_at")
        revoked_at_value = value["revoked_at"]
        revoked_at = (
            None if revoked_at_value is None else _timestamp(revoked_at_value, "revoked_at")
        )
        if revoked_at is not None and revoked_at < effective_at:
            raise ConsentValidationError("revoked_at cannot precede effective_at")
        return cls(
            schema_version=CONSENT_SCHEMA_VERSION,
            consent_id=consent_id,
            policy_version=value["policy_version"],
            consent_text_version=value["consent_text_version"],
            subject_ref=subject_ref,
            purpose=purpose,
            scope=tuple(sorted(scope)),
            recipients=tuple(sorted(recipients)),
            effective_at=effective_at,
            expires_at=expires_at,
            revoked_at=revoked_at,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "consent_id": self.consent_id,
            "policy_version": self.policy_version,
            "consent_text_version": self.consent_text_version,
            "subject_ref": self.subject_ref,
            "purpose": self.purpose,
            "scope": list(self.scope),
            "recipients": list(self.recipients),
            "effective_at": self.effective_at,
            "expires_at": self.expires_at,
            "revoked_at": self.revoked_at,
        }


@dataclass(frozen=True)
class ConsentPolicy:
    """Deployment approvals are explicit; defaults never authorize human-data use."""

    policy_version: str = CONSENT_POLICY_VERSION
    alert_only_mode: bool = True
    human_data_enabled: bool = False
    ethics_approval: bool = False
    privacy_legal_approval: bool = False
    data_rights_approval: bool = False
    controller_approval: bool = False
    retention_policy_approved: bool = False

    def __post_init__(self) -> None:
        if (
            not isinstance(self.policy_version, str)
            or not SAFE_REFERENCE.fullmatch(self.policy_version)
        ):
            raise ConsentValidationError("policy_version must be a bounded version identifier")
        for name in (
            "alert_only_mode", "human_data_enabled", "ethics_approval",
            "privacy_legal_approval", "data_rights_approval",
            "controller_approval", "retention_policy_approved",
        ):
            if type(getattr(self, name)) is not bool:
                raise ConsentValidationError(f"{name} must be an explicit boolean")

    @property
    def human_data_authorized(self) -> bool:
        return bool(
            self.human_data_enabled
            and self.ethics_approval
            and self.privacy_legal_approval
            and self.data_rights_approval
            and self.controller_approval
            and self.retention_policy_approved
        )


@dataclass(frozen=True)
class ConsentDecision:
    allowed: bool
    reason_code: str
    consent_id: str | None = None
