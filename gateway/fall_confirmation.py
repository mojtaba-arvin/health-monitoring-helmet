"""Validation for the optional protocol-v1 fall-confirmation event extension.

The extension is policy evidence only. It is not a diagnosis, emergency call,
or dispatch instruction. Keep this validator bounded and dependency-free.
"""
from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

_U32_MAX = (1 << 32) - 1
_U64_MAX = (1 << 64) - 1
_U64_DECIMAL = re.compile(r"^(0|[1-9][0-9]{0,19})$")
_STATE_VALUES = {"candidate_needs_review", "confirmed_by_policy"}
_REASON_VALUES = {
    "none",
    "candidate_from_future",
    "candidate_stale",
    "candidate_policy_version_mismatch",
    "clock_domain_mismatch",
    "insufficient_corroboration",
}
_MOTION_STATUS_VALUES = {"valid", "fault", "missing", "stale", "saturated", "invalid", "transport_fault", "device_fault", "fifo_overrun"}
_MOTION_QUALITY_VALUES = {"valid", "warmup", "unavailable"}
_SOURCE_KIND_VALUES = {"independent_sensor", "authorized_review"}

_EXTENSION_KEYS = {
    "state",
    "reason",
    "candidate",
    "motion",
    "candidate_policy_version",
    "confirmation_policy_version",
    "accepted_sources",
    "accepted_source_count",
    "required_independent_sources",
    "rejected_evidence_count",
    "common_timestamp_us",
    "clock_domain_id",
}
_CANDIDATE_KEYS = {
    "profile_id",
    "profile_revision",
    "driver_id",
    "driver_version",
    "configuration_id",
    "start_sequence",
    "end_sequence",
    "start_timestamp_us",
    "end_timestamp_us",
}
_MOTION_KEYS = {
    "status",
    "quality",
    "acceleration_lsb_micro_m_s2",
    "angular_rate_lsb_micro_rad_s",
    "algorithm_version",
}
_SOURCE_KEYS = {"kind", "source_id"}


def _object(value: Any, name: str, expected_keys: set[str]) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be an object")
    if set(value.keys()) != expected_keys:
        raise ValueError(f"{name} must contain exactly the declared fields")
    return value


def _integer(value: Any, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if value < minimum or value > maximum:
        raise ValueError(f"{name} is outside the permitted range")
    return value


def _choice(value: Any, name: str, choices: set[str]) -> str:
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{name} is not a supported value")
    return value


def _u64_decimal(value: Any, name: str) -> str:
    """Keep CBOR uint64 values lossless in canonical JSON and browser clients."""
    if not isinstance(value, str) or not _U64_DECIMAL.fullmatch(value):
        raise ValueError(f"{name} must be a canonical unsigned 64-bit decimal string")
    if int(value) > _U64_MAX:
        raise ValueError(f"{name} is outside the unsigned 64-bit range")
    return value


def validate_fall_confirmation(value: Any) -> dict[str, Any]:
    """Return a normalized, bounded fall-confirmation extension or raise ValueError."""
    extension = _object(value, "fall_confirmation", _EXTENSION_KEYS)
    state = _choice(extension["state"], "fall_confirmation.state", _STATE_VALUES)
    reason = _choice(extension["reason"], "fall_confirmation.reason", _REASON_VALUES)

    raw_candidate = _object(extension["candidate"], "fall_confirmation.candidate", _CANDIDATE_KEYS)
    candidate = {
        "profile_id": _integer(raw_candidate["profile_id"], "candidate.profile_id", 1, _U32_MAX),
        "profile_revision": _integer(raw_candidate["profile_revision"], "candidate.profile_revision", 1, _U32_MAX),
        "driver_id": _integer(raw_candidate["driver_id"], "candidate.driver_id", 1, _U32_MAX),
        "driver_version": _integer(raw_candidate["driver_version"], "candidate.driver_version", 1, _U32_MAX),
        "configuration_id": _integer(raw_candidate["configuration_id"], "candidate.configuration_id", 1, _U32_MAX),
        "start_sequence": _u64_decimal(raw_candidate["start_sequence"], "candidate.start_sequence"),
        "end_sequence": _u64_decimal(raw_candidate["end_sequence"], "candidate.end_sequence"),
        "start_timestamp_us": _u64_decimal(raw_candidate["start_timestamp_us"], "candidate.start_timestamp_us"),
        "end_timestamp_us": _u64_decimal(raw_candidate["end_timestamp_us"], "candidate.end_timestamp_us"),
    }
    if int(candidate["start_sequence"]) >= int(candidate["end_sequence"]):
        raise ValueError("candidate sequence window must be increasing")
    if int(candidate["start_timestamp_us"]) > int(candidate["end_timestamp_us"]):
        raise ValueError("candidate timestamp window must be ordered")

    raw_motion = _object(extension["motion"], "fall_confirmation.motion", _MOTION_KEYS)
    motion = {
        "status": _choice(raw_motion["status"], "motion.status", _MOTION_STATUS_VALUES),
        "quality": _choice(raw_motion["quality"], "motion.quality", _MOTION_QUALITY_VALUES),
        "acceleration_lsb_micro_m_s2": _integer(raw_motion["acceleration_lsb_micro_m_s2"], "motion.acceleration_lsb_micro_m_s2", 1, _U32_MAX),
        "angular_rate_lsb_micro_rad_s": _integer(raw_motion["angular_rate_lsb_micro_rad_s"], "motion.angular_rate_lsb_micro_rad_s", 1, _U32_MAX),
        "algorithm_version": _integer(raw_motion["algorithm_version"], "motion.algorithm_version", 1, 65535),
    }

    candidate_policy_version = _integer(
        extension["candidate_policy_version"], "candidate_policy_version", 1, 65535
    )
    confirmation_policy_version = _integer(
        extension["confirmation_policy_version"], "confirmation_policy_version", 1, 65535
    )
    required_sources = _integer(
        extension["required_independent_sources"], "required_independent_sources", 1, 4
    )
    accepted_source_count = _integer(extension["accepted_source_count"], "accepted_source_count", 0, 4)
    rejected_evidence_count = _integer(extension["rejected_evidence_count"], "rejected_evidence_count", 0, 255)
    common_timestamp_us = _u64_decimal(extension["common_timestamp_us"], "common_timestamp_us")
    clock_domain_id = _integer(extension["clock_domain_id"], "clock_domain_id", 1, _U32_MAX)

    raw_sources = extension["accepted_sources"]
    if not isinstance(raw_sources, list) or len(raw_sources) > 4:
        raise ValueError("accepted_sources must be a list of at most four source references")
    accepted_sources: list[dict[str, Any]] = []
    seen_sources: set[tuple[str, int]] = set()
    for index, raw_source in enumerate(raw_sources):
        source = _object(raw_source, f"accepted_sources[{index}]", _SOURCE_KEYS)
        kind = _choice(source["kind"], f"accepted_sources[{index}].kind", _SOURCE_KIND_VALUES)
        source_id = _integer(source["source_id"], f"accepted_sources[{index}].source_id", 1, _U32_MAX)
        identity = (kind, source_id)
        if identity in seen_sources:
            raise ValueError("accepted_sources must contain unique source references")
        seen_sources.add(identity)
        accepted_sources.append({"kind": kind, "source_id": source_id})

    if accepted_source_count != len(accepted_sources):
        raise ValueError("accepted_source_count must equal the accepted_sources length")
    if state == "confirmed_by_policy":
        if reason != "none":
            raise ValueError("confirmed_by_policy requires reason=none")
        if motion["status"] != "valid" or motion["quality"] != "valid":
            raise ValueError("confirmed_by_policy requires valid motion status and quality")
        if accepted_source_count < required_sources:
            raise ValueError("confirmed_by_policy requires the configured independent source count")
    else:
        if reason == "none":
            raise ValueError("candidate_needs_review requires an explicit reason")
        if reason == "insufficient_corroboration" and accepted_source_count >= required_sources:
            raise ValueError("insufficient_corroboration requires fewer accepted sources than required")

    return {
        "state": state,
        "reason": reason,
        "candidate": candidate,
        "motion": motion,
        "candidate_policy_version": candidate_policy_version,
        "confirmation_policy_version": confirmation_policy_version,
        "accepted_sources": accepted_sources,
        "accepted_source_count": accepted_source_count,
        "required_independent_sources": required_sources,
        "rejected_evidence_count": rejected_evidence_count,
        "common_timestamp_us": common_timestamp_us,
        "clock_domain_id": clock_domain_id,
    }
