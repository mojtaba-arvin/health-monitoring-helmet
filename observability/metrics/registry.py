"""Thread-safe, bounded-cardinality operational metrics registry."""

from __future__ import annotations

import math
import threading
from collections.abc import Mapping
from typing import Any, TypedDict

SOURCE_CLASSES = ("synthetic", "non_human_bench", "live")
COMPONENTS = ("gateway", "central", "simulator", "dashboard", "worker_app")
OUTBOX_COMPONENTS = ("gateway", "central")
STAGES = (
    "produced_to_gateway_received",
    "gateway_to_central_received",
    "central_to_published",
    "published_to_client_received",
    "client_received_to_rendered",
    "end_to_end",
)
HISTOGRAM_BUCKETS_SECONDS = (
    0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0
)


class MetricsValidationError(ValueError):
    """An observation is outside the bounded operational metrics contract."""


class _Histogram(TypedDict):
    buckets: list[int]
    sum: float
    count: int


def _enum(value: Any, allowed: tuple[str, ...], field: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise MetricsValidationError(f"{field} is not an allowed value")
    return value


def _finite_nonnegative(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MetricsValidationError(f"{field} must be numeric")
    try:
        result = float(value)
    except OverflowError as exc:
        raise MetricsValidationError(f"{field} is outside the numeric range") from exc
    if not math.isfinite(result) or result < 0:
        raise MetricsValidationError(f"{field} must be finite and non-negative")
    return result


def _count(value: Any, field: str) -> int:
    if type(value) is not int or value < 0:
        raise MetricsValidationError(f"{field} must be a non-negative integer")
    return value


def _number(value: int | float) -> str:
    if isinstance(value, int):
        return str(value)
    return format(value, ".15g")


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(values: Mapping[str, str]) -> str:
    if not values:
        return ""
    rendered = ",".join(
        f'{key}="{_escape_label(value)}"'
        for key, value in sorted(values.items())
    )
    return "{" + rendered + "}"


class MetricsRegistry:
    """Aggregate counters and gauges without retaining event or device identities."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ingest_events: dict[str, int] = {
            source: 0 for source in SOURCE_CLASSES
        }
        self._devices: dict[tuple[str, str], int] = {
            (source, state): 0
            for source in SOURCE_CLASSES
            for state in ("online", "offline")
        }
        self._outbox_depth: dict[str, int] = {
            component: 0 for component in OUTBOX_COMPONENTS
        }
        self._schema_errors: dict[tuple[str, str], int] = {
            (component, source): 0
            for component in COMPONENTS
            for source in SOURCE_CLASSES
        }
        self._alert_feedback: dict[str, int] = {
            source: 0 for source in SOURCE_CLASSES
        }
        self._latency: dict[tuple[str, str], _Histogram] = {
            (source, stage): {
                "buckets": [0 for _ in HISTOGRAM_BUCKETS_SECONDS],
                "sum": 0.0,
                "count": 0,
            }
            for source in SOURCE_CLASSES
            for stage in STAGES
        }

    def record_ingest(self, source_class: str) -> None:
        source = _enum(source_class, SOURCE_CLASSES, "source_class")
        with self._lock:
            self._ingest_events[source] += 1

    def _observe_latency_locked(
        self, source: str, stage: str, sample_seconds: float
    ) -> None:
        histogram = self._latency[(source, stage)]
        for index, boundary in enumerate(HISTOGRAM_BUCKETS_SECONDS):
            if sample_seconds <= boundary:
                histogram["buckets"][index] += 1
        histogram["sum"] += sample_seconds
        histogram["count"] += 1

    def observe_stage_latency(
        self, source_class: str, stage: str, seconds: int | float
    ) -> None:
        source = _enum(source_class, SOURCE_CLASSES, "source_class")
        stage_name = _enum(stage, STAGES, "stage")
        sample = _finite_nonnegative(seconds, "seconds")
        with self._lock:
            self._observe_latency_locked(source, stage_name, sample)

    def observe_stage_latencies_ms(
        self, source_class: str, durations_ms: Mapping[str, Any]
    ) -> None:
        source = _enum(source_class, SOURCE_CLASSES, "source_class")
        if not isinstance(durations_ms, Mapping) or not durations_ms:
            raise MetricsValidationError("durations_ms must be a non-empty object")
        if any(stage not in STAGES for stage in durations_ms):
            raise MetricsValidationError("durations_ms contains an unknown stage")
        samples = {
            stage: _finite_nonnegative(value, "milliseconds") / 1000.0
            for stage, value in durations_ms.items()
        }
        with self._lock:
            for stage, sample in samples.items():
                self._observe_latency_locked(source, stage, sample)

    def set_device_counts(self, source_class: str, online: int, offline: int) -> None:
        source = _enum(source_class, SOURCE_CLASSES, "source_class")
        online_count = _count(online, "online")
        offline_count = _count(offline, "offline")
        with self._lock:
            self._devices[(source, "online")] = online_count
            self._devices[(source, "offline")] = offline_count

    def set_outbox_depth(self, component: str, depth: int) -> None:
        owner = _enum(component, OUTBOX_COMPONENTS, "component")
        value = _count(depth, "depth")
        with self._lock:
            self._outbox_depth[owner] = value

    def record_schema_error(self, component: str, source_class: str) -> None:
        owner = _enum(component, COMPONENTS, "component")
        source = _enum(source_class, SOURCE_CLASSES, "source_class")
        with self._lock:
            self._schema_errors[(owner, source)] += 1

    def record_alert_feedback(self, source_class: str) -> None:
        source = _enum(source_class, SOURCE_CLASSES, "source_class")
        with self._lock:
            self._alert_feedback[source] += 1

    def render(self) -> str:
        """Render deterministic Prometheus text exposition format 0.0.4."""
        lines: list[str] = []
        with self._lock:
            lines.extend((
                "# HELP imenegar_ingest_events_total Total ingested events by source class.",
                "# TYPE imenegar_ingest_events_total counter",
            ))
            for source in SOURCE_CLASSES:
                labels = _labels({"source_class": source})
                lines.append(
                    f"imenegar_ingest_events_total{labels} {self._ingest_events[source]}"
                )

            lines.extend((
                "# HELP imenegar_stage_latency_seconds Observed lifecycle latency in seconds.",
                "# TYPE imenegar_stage_latency_seconds histogram",
            ))
            for source in SOURCE_CLASSES:
                for stage in STAGES:
                    histogram = self._latency[(source, stage)]
                    for index, boundary in enumerate(HISTOGRAM_BUCKETS_SECONDS):
                        labels = _labels({
                            "le": _number(boundary),
                            "source_class": source,
                            "stage": stage,
                        })
                        lines.append(
                            f"imenegar_stage_latency_seconds_bucket{labels} "
                            f"{histogram['buckets'][index]}"
                        )
                    labels = _labels({
                        "le": "+Inf",
                        "source_class": source,
                        "stage": stage,
                    })
                    lines.append(
                        f"imenegar_stage_latency_seconds_bucket{labels} "
                        f"{histogram['count']}"
                    )
                    base_labels = _labels({
                        "source_class": source,
                        "stage": stage,
                    })
                    lines.append(
                        f"imenegar_stage_latency_seconds_sum{base_labels} "
                        f"{_number(histogram['sum'])}"
                    )
                    lines.append(
                        f"imenegar_stage_latency_seconds_count{base_labels} "
                        f"{histogram['count']}"
                    )

            lines.extend((
                "# HELP imenegar_devices Current aggregate device counts by source class and state.",
                "# TYPE imenegar_devices gauge",
            ))
            for source in SOURCE_CLASSES:
                for state in ("online", "offline"):
                    labels = _labels({"source_class": source, "state": state})
                    lines.append(
                        f"imenegar_devices{labels} {self._devices[(source, state)]}"
                    )

            lines.extend((
                "# HELP imenegar_outbox_depth Current durable outbox depth by component.",
                "# TYPE imenegar_outbox_depth gauge",
            ))
            for component in OUTBOX_COMPONENTS:
                labels = _labels({"component": component})
                lines.append(
                    f"imenegar_outbox_depth{labels} {self._outbox_depth[component]}"
                )

            lines.extend((
                "# HELP imenegar_schema_errors_total Total schema validation errors.",
                "# TYPE imenegar_schema_errors_total counter",
            ))
            for component in COMPONENTS:
                for source in SOURCE_CLASSES:
                    labels = _labels({
                        "component": component,
                        "source_class": source,
                    })
                    lines.append(
                        f"imenegar_schema_errors_total{labels} "
                        f"{self._schema_errors[(component, source)]}"
                    )

            lines.extend((
                "# HELP imenegar_alert_feedback_total Total alert feedback events by source class.",
                "# TYPE imenegar_alert_feedback_total counter",
            ))
            for source in SOURCE_CLASSES:
                labels = _labels({"source_class": source})
                lines.append(
                    f"imenegar_alert_feedback_total{labels} "
                    f"{self._alert_feedback[source]}"
                )
        return "\n".join(lines) + "\n"
