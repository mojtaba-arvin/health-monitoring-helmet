"""Deterministic gateway-side stage timestamp capture for correlated telemetry traces."""
from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

STAGE_ORDER = (
    "produced_at",
    "gateway_received_at",
    "central_received_at",
    "published_at",
    "client_received_at",
    "rendered_at",
)
SOURCE_CLASSES = frozenset({"synthetic", "non_human_bench", "live"})


class LatencyTraceError(ValueError):
    """A latency trace violates its identity, provenance, or stage contract."""


def _timestamp(value: Any, stage: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LatencyTraceError(f"{stage} must be a finite numeric timestamp or None")
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise LatencyTraceError(f"{stage} must be a finite non-negative timestamp")
    return result


def start_trace(
    event_id: str,
    *,
    source_class: str,
    human_data: bool,
    produced_at: float | int | None,
) -> dict[str, Any]:
    """Start a trace without inventing a missing device/producer clock value."""
    if not isinstance(event_id, str) or not event_id or len(event_id) > 128:
        raise LatencyTraceError("event_id must be a non-empty bounded identifier")
    if not isinstance(source_class, str) or source_class not in SOURCE_CLASSES:
        raise LatencyTraceError("source_class must be synthetic, non_human_bench, or live")
    if type(human_data) is not bool:
        raise LatencyTraceError("human_data must be an explicit boolean")
    if source_class in {"synthetic", "non_human_bench"} and human_data:
        raise LatencyTraceError("non-human fixture provenance cannot be marked as human data")
    return {
        "schema_version": 1,
        "event_id": event_id,
        "source_class": source_class,
        "human_data": human_data,
        "timestamps": {"produced_at": _timestamp(produced_at, "produced_at")},
    }


def record_stage(
    trace: Mapping[str, Any],
    stage: str,
    timestamp: float | int | None,
) -> dict[str, Any]:
    """Append one ordered stage; absent values remain absent rather than interpolated."""
    if not isinstance(trace, Mapping):
        raise LatencyTraceError("trace must be a mapping")
    if stage not in STAGE_ORDER:
        raise LatencyTraceError(f"unknown latency stage: {stage}")
    event_id = trace.get("event_id")
    source_class = trace.get("source_class")
    human_data = trace.get("human_data")
    timestamps = trace.get("timestamps")
    if (
        not isinstance(event_id, str) or not event_id
        or not isinstance(source_class, str) or source_class not in SOURCE_CLASSES
        or type(human_data) is not bool
        or not isinstance(timestamps, Mapping)
    ):
        raise LatencyTraceError("trace identity, provenance, or timestamps are invalid")
    if stage in timestamps:
        raise LatencyTraceError(f"{stage} was already recorded")
    stage_index = STAGE_ORDER.index(stage)
    existing = [STAGE_ORDER.index(name) for name in timestamps if name in STAGE_ORDER]
    if existing and stage_index <= max(existing):
        raise LatencyTraceError("latency stages must be appended in lifecycle order")
    updated = dict(trace)
    updated_timestamps = dict(timestamps)
    updated_timestamps[stage] = _timestamp(timestamp, stage)
    updated["timestamps"] = updated_timestamps
    return updated


def record_gateway_received(
    trace: Mapping[str, Any],
    received_at: float | int | None,
) -> dict[str, Any]:
    """Record the Gateway ingress clock for the same immutable event identity."""
    return record_stage(trace, "gateway_received_at", received_at)
