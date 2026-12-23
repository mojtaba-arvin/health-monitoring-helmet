"""Stable common sample and independent ground-truth contracts for simulator scenarios."""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ScenarioSample:
    """One observable, HAL-shaped sample in the common scenario envelope."""

    sensor_role: str
    sequence: int
    timestamp_us: int
    source: str
    status: str
    evidence_class: str
    payload: dict[str, Any]

    def __post_init__(self) -> None:
        if not self.sensor_role:
            raise ValueError("sensor_role is required")
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("sample sequence must be a non-negative integer")
        if type(self.timestamp_us) is not int or self.timestamp_us < 0:
            raise ValueError("sample timestamp must be a non-negative integer")
        if self.source != "SIMULATED":
            raise ValueError("scenario samples must retain SIMULATED source provenance")
        if self.evidence_class != "synthetic":
            raise ValueError("scenario samples must remain classified as synthetic")
        if not isinstance(self.status, str) or not self.status:
            raise ValueError("sample status is required")
        if not isinstance(self.payload, dict):
            raise ValueError("sample payload must be a dictionary")

    def to_dict(self) -> dict[str, Any]:
        return {
            "sensor_role": self.sensor_role,
            "sequence": self.sequence,
            "timestamp_us": self.timestamp_us,
            "source": self.source,
            "status": self.status,
            "evidence_class": self.evidence_class,
            "payload": self.payload,
        }


@dataclass(frozen=True)
class GroundTruthEvent:
    """Generator-only labels kept outside every detector/estimator sample."""

    sensor_role: str
    sequence_start: int
    sequence_end: int
    timestamp_start_us: int
    timestamp_end_us: int
    label: str
    payload: dict[str, Any]
    source: str = "SIMULATOR_GROUND_TRUTH"
    evidence_class: str = "synthetic"

    def __post_init__(self) -> None:
        if not self.sensor_role or not self.label:
            raise ValueError("ground-truth sensor role and label are required")
        if (
            type(self.sequence_start) is not int
            or type(self.sequence_end) is not int
            or self.sequence_start < 0
            or self.sequence_end <= self.sequence_start
        ):
            raise ValueError("ground-truth sequence interval must be non-empty and half-open")
        if (
            type(self.timestamp_start_us) is not int
            or type(self.timestamp_end_us) is not int
            or self.timestamp_start_us < 0
            or self.timestamp_end_us < self.timestamp_start_us
        ):
            raise ValueError("ground-truth timestamps must be non-negative and ordered")
        if self.source != "SIMULATOR_GROUND_TRUTH" or self.evidence_class != "synthetic":
            raise ValueError("ground truth must remain explicitly simulator-only")
        if not isinstance(self.payload, dict):
            raise ValueError("ground-truth payload must be a dictionary")

    def to_dict(self) -> dict[str, Any]:
        return {
            "sensor_role": self.sensor_role,
            "sequence_start": self.sequence_start,
            "sequence_end": self.sequence_end,
            "timestamp_start_us": self.timestamp_start_us,
            "timestamp_end_us": self.timestamp_end_us,
            "label": self.label,
            "source": self.source,
            "evidence_class": self.evidence_class,
            "payload": self.payload,
        }


@dataclass(frozen=True)
class ScenarioRun:
    """Deterministic multi-sensor replay with a strict evidence boundary."""

    profile_id: str
    profile_version: int
    seed: int
    duration_seconds: int
    sensor_roles: tuple[str, ...]
    samples: tuple[ScenarioSample, ...]
    ground_truth: tuple[GroundTruthEvent, ...]
    evidence_scope: str = "SOFTWARE_SIMULATION_ONLY"
    activation_allowed: bool = False

    def __post_init__(self) -> None:
        if not self.profile_id:
            raise ValueError("profile_id is required")
        if type(self.profile_version) is not int or self.profile_version < 1:
            raise ValueError("profile_version must be positive")
        if type(self.seed) is not int or not 0 <= self.seed <= 0xFFFFFFFFFFFFFFFF:
            raise ValueError("seed must be an unsigned 64-bit integer")
        if type(self.duration_seconds) is not int or self.duration_seconds <= 0:
            raise ValueError("duration_seconds must be positive")
        if not self.sensor_roles or len(set(self.sensor_roles)) != len(self.sensor_roles):
            raise ValueError("sensor_roles must be non-empty and unique")
        if self.evidence_scope != "SOFTWARE_SIMULATION_ONLY" or self.activation_allowed is not False:
            raise ValueError("simulator output cannot authorize physical activation or HIL evidence")
        if not isinstance(self.samples, tuple) or any(
            not isinstance(sample, ScenarioSample) for sample in self.samples
        ):
            raise ValueError("samples must contain ScenarioSample values")
        if not isinstance(self.ground_truth, tuple) or any(
            not isinstance(event, GroundTruthEvent) for event in self.ground_truth
        ):
            raise ValueError("ground_truth must contain GroundTruthEvent values")
        allowed_roles = set(self.sensor_roles)
        duration_us = self.duration_seconds * 1_000_000
        if any(
            sample.sensor_role not in allowed_roles or sample.timestamp_us >= duration_us
            for sample in self.samples
        ):
            raise ValueError("samples must use declared roles and remain inside the shift")
        if any(event.sensor_role not in allowed_roles for event in self.ground_truth):
            raise ValueError("ground truth must use declared sensor roles")
        present_roles = {sample.sensor_role for sample in self.samples}
        if present_roles != allowed_roles:
            raise ValueError("every declared sensor role must emit at least one sample")

    def to_dict(self) -> dict[str, Any]:
        ordered_samples = sorted(
            self.samples,
            key=lambda sample: (
                sample.timestamp_us,
                sample.sensor_role,
                sample.sequence,
                str(sample.payload.get("channel", "")),
            ),
        )
        ordered_truth = sorted(
            self.ground_truth,
            key=lambda event: (
                event.timestamp_start_us,
                event.sensor_role,
                event.sequence_start,
                event.label,
            ),
        )
        sample_counts = Counter(sample.sensor_role for sample in ordered_samples)
        invalid_counts = Counter(
            sample.sensor_role for sample in ordered_samples if sample.status != "valid"
        )
        truth_counts = Counter(event.sensor_role for event in ordered_truth)
        return {
            "schema_version": 1,
            "profile_id": self.profile_id,
            "profile_version": self.profile_version,
            "seed": self.seed,
            "duration_seconds": self.duration_seconds,
            "sensor_roles": list(self.sensor_roles),
            "evidence_scope": self.evidence_scope,
            "activation_allowed": self.activation_allowed,
            "summary": {
                "sample_count": len(ordered_samples),
                "sample_counts": dict(sorted(sample_counts.items())),
                "invalid_counts": dict(sorted(invalid_counts.items())),
                "ground_truth_event_count": len(ordered_truth),
                "ground_truth_counts": dict(sorted(truth_counts.items())),
            },
            "samples": [sample.to_dict() for sample in ordered_samples],
            "ground_truth": [event.to_dict() for event in ordered_truth],
        }


def serialize_run(run: ScenarioRun) -> str:
    """Serialize a run canonically so the same profile/seed has byte-identical output."""
    return json.dumps(run.to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False)
