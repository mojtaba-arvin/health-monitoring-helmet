"""Central/client stage timing analysis and deterministic latency percentiles."""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

from gateway.latency import (
    STAGE_ORDER,
    SOURCE_CLASSES,
    LatencyTraceError,
    _timestamp,
    record_stage as _record_stage,
)

_STAGE_PAIRS = (
    ("produced_at", "gateway_received_at", "produced_to_gateway_received_ms"),
    ("gateway_received_at", "central_received_at", "gateway_to_central_received_ms"),
    ("central_received_at", "published_at", "central_to_published_ms"),
    ("published_at", "client_received_at", "published_to_client_received_ms"),
    ("client_received_at", "rendered_at", "client_received_to_rendered_ms"),
)


def record_central_received(trace: Mapping[str, Any], timestamp: float | int | None) -> dict[str, Any]:
    return _record_stage(trace, "central_received_at", timestamp)


def record_published(trace: Mapping[str, Any], timestamp: float | int | None) -> dict[str, Any]:
    return _record_stage(trace, "published_at", timestamp)


def record_client_received(trace: Mapping[str, Any], timestamp: float | int | None) -> dict[str, Any]:
    return _record_stage(trace, "client_received_at", timestamp)


def record_rendered(trace: Mapping[str, Any], timestamp: float | int | None) -> dict[str, Any]:
    return _record_stage(trace, "rendered_at", timestamp)


def analyze_trace(trace: Mapping[str, Any]) -> dict[str, Any]:
    """Return observed durations and explicit missing/clock-anomaly evidence."""
    if not isinstance(trace, Mapping):
        raise LatencyTraceError("trace must be a mapping")
    timestamps = trace.get("timestamps")
    if (
        not isinstance(timestamps, Mapping)
        or not isinstance(trace.get("event_id"), str)
        or not trace.get("event_id")
        or not isinstance(trace.get("source_class"), str)
        or trace.get("source_class") not in SOURCE_CLASSES
        or type(trace.get("human_data")) is not bool
        or set(timestamps) - set(STAGE_ORDER)
    ):
        raise LatencyTraceError("trace identity, provenance, or timestamps are invalid")
    normalized = {
        stage: _timestamp(timestamps.get(stage), stage)
        for stage in STAGE_ORDER
    }
    missing = [stage for stage in STAGE_ORDER if normalized[stage] is None]
    anomalies = []
    durations = {}
    for previous, current, name in _STAGE_PAIRS:
        left, right = normalized[previous], normalized[current]
        if left is None or right is None:
            durations[name] = None
        elif right < left:
            anomalies.append({"from": previous, "to": current})
            durations[name] = None
        else:
            durations[name] = round((right - left) * 1000.0, 6)
    if not missing and not anomalies:
        durations["end_to_end_ms"] = round(
            (normalized["rendered_at"] - normalized["produced_at"]) * 1000.0, 6
        )
    else:
        durations["end_to_end_ms"] = None
    return {
        "event_id": trace.get("event_id"),
        "source_class": trace.get("source_class"),
        "human_data": trace.get("human_data"),
        "timestamps": normalized,
        "stage_durations_ms": durations,
        "missing_stages": missing,
        "clock_anomalies": anomalies,
        "status": "complete" if not missing and not anomalies else (
            "clock_anomaly" if anomalies else "incomplete"
        ),
    }


def percentile(values: Iterable[float], percentile_value: float) -> float | None:
    """Nearest-rank percentile, deterministic for fixed samples; no SLO threshold implied."""
    if isinstance(percentile_value, bool) or not isinstance(percentile_value, (int, float)):
        raise ValueError("percentile must be numeric")
    p = float(percentile_value)
    if not math.isfinite(p) or not 0 <= p <= 100:
        raise ValueError("percentile must be between 0 and 100")
    samples = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("latency samples must be numeric")
        sample = float(value)
        if not math.isfinite(sample) or sample < 0:
            raise ValueError("latency samples must be finite and non-negative")
        samples.append(sample)
    if not samples:
        return None
    samples.sort()
    rank = max(1, math.ceil((p / 100.0) * len(samples)))
    return samples[rank - 1]


def aggregate_traces(traces: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate only within identical provenance classes; never merge simulated/live data."""
    analyzed = [analyze_trace(trace) for trace in traces]
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in analyzed:
        source_class = item["source_class"]
        if source_class not in {"synthetic", "non_human_bench", "live"}:
            raise LatencyTraceError("trace has an unsupported source_class")
        grouped[source_class].append(item)

    groups = {}
    duration_names = [name for _, _, name in _STAGE_PAIRS] + ["end_to_end_ms"]
    for source_class in sorted(grouped):
        items = grouped[source_class]
        missing_counts = {
            stage: sum(stage in item["missing_stages"] for item in items)
            for stage in STAGE_ORDER
        }
        percentiles = {}
        for duration_name in duration_names:
            samples = [
                item["stage_durations_ms"][duration_name]
                for item in items
                if item["stage_durations_ms"][duration_name] is not None
            ]
            percentiles[duration_name] = {
                "p50": percentile(samples, 50),
                "p95": percentile(samples, 95),
                "p99": percentile(samples, 99),
                "sample_count": len(samples),
            }
        groups[source_class] = {
            "sample_count": len(items),
            "complete_count": sum(item["status"] == "complete" for item in items),
            "missing_stage_counts": missing_counts,
            "clock_anomaly_count": sum(len(item["clock_anomalies"]) for item in items),
            "percentiles_ms": percentiles,
        }
    return {
        "sample_count": len(analyzed),
        "groups": groups,
        "traces": analyzed,
        "candidate_targets_enforced": False,
    }
