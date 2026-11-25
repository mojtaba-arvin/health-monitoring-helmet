"""Synthetic-only event metrics with deterministic wearer-cluster bootstrap CIs."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from statistics import median
from typing import Optional, Sequence

_MASK64 = 0xFFFFFFFFFFFFFFFF
_NONZERO_SEED = 0x9E3779B97F4A7C15
_MULTIPLIER = 0x2545F4914F6CDD1D
_VALIDATION_SCOPE = "implementation_verification_only"


@dataclass(frozen=True)
class WearerDay:
    """Synthetic event outcomes and exposure for one wearer on one day."""

    wearer_id: str
    day_id: str
    exposure_hours: float
    true_events: int
    detected_events: int
    false_alarms: int
    latencies_ms: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.wearer_id, str) or not self.wearer_id.strip():
            raise ValueError("wearer_id must be a non-empty string")
        if not isinstance(self.day_id, str) or not self.day_id.strip():
            raise ValueError("day_id must be a non-empty string")
        if (
            isinstance(self.exposure_hours, bool)
            or not isinstance(self.exposure_hours, (int, float))
            or not isfinite(self.exposure_hours)
            or not 0 < self.exposure_hours <= 24
        ):
            raise ValueError("exposure_hours must be greater than 0 and at most 24")
        for name, value in (
            ("true_events", self.true_events),
            ("detected_events", self.detected_events),
            ("false_alarms", self.false_alarms),
        ):
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.detected_events > self.true_events:
            raise ValueError("detected_events cannot exceed true_events")
        if not isinstance(self.latencies_ms, tuple):
            raise ValueError("latencies_ms must be an immutable tuple")
        if len(self.latencies_ms) != self.detected_events:
            raise ValueError("one latency is required for each detected event")
        for latency in self.latencies_ms:
            if (
                isinstance(latency, bool)
                or not isinstance(latency, (int, float))
                or not isfinite(latency)
                or latency < 0
            ):
                raise ValueError("latencies_ms must contain finite non-negative numbers")


@dataclass(frozen=True)
class MetricsReport:
    """Metrics and explicit claims boundary for synthetic implementation checks."""

    source_kind: str
    validation_scope: str
    physiological_accuracy_claims_allowed: bool
    wearer_day_records: int
    unique_wearers: int
    exposure_wearer_days: float
    true_events: int
    detected_events: int
    false_alarms: int
    event_sensitivity: Optional[float]
    event_sensitivity_ci95: Optional[tuple[float, float]]
    false_alarms_per_wearer_day: float
    false_alarm_rate_ci95: tuple[float, float]
    median_latency_ms: Optional[float]
    p95_latency_ms: Optional[float]
    median_latency_ci95: Optional[tuple[float, float]]
    confidence_level: float
    confidence_interval_method: str
    bootstrap_samples: int
    seed: int


class _BootstrapRng:
    """Fixed xorshift64* sampler so bootstrap replay is version-independent."""

    def __init__(self, seed: int) -> None:
        self._state = seed if seed != 0 else _NONZERO_SEED

    def _next_u64(self) -> int:
        value = self._state
        value ^= value >> 12
        value ^= (value << 25) & _MASK64
        value ^= value >> 27
        self._state = value & _MASK64
        return (self._state * _MULTIPLIER) & _MASK64

    def randbelow(self, upper: int) -> int:
        limit = (1 << 64) - ((1 << 64) % upper)
        while True:
            value = self._next_u64()
            if value < limit:
                return value % upper


def _quantile(values: Sequence[float], probability: float) -> float:
    ordered = sorted(values)
    position = probability * (len(ordered) - 1)
    lower_index = int(position)
    upper_index = min(lower_index + 1, len(ordered) - 1)
    fraction = position - lower_index
    lower = ordered[lower_index]
    upper = ordered[upper_index]
    return lower + fraction * (upper - lower)


def _interval(
    values: Sequence[float], confidence_level: float
) -> Optional[tuple[float, float]]:
    if not values:
        return None
    tail = (1.0 - confidence_level) / 2.0
    return (_quantile(values, tail), _quantile(values, 1.0 - tail))


def compute_metrics(
    wearer_days: Sequence[WearerDay],
    *,
    bootstrap_samples: int = 1000,
    seed: int = 0,
    confidence_level: float = 0.95,
    source_kind: str = "synthetic",
) -> MetricsReport:
    """Compute synthetic-only event metrics and wearer-cluster bootstrap intervals.

    Observed data is deliberately rejected here. Real-data evaluation belongs to
    the separately gated M1-EVAL workflow and its schema-v2 evidence manifest.
    """
    if source_kind != "synthetic":
        raise ValueError(
            "observed data requires the separately gated M1-EVAL workflow"
        )
    days = tuple(wearer_days)
    if not days:
        raise ValueError("at least one wearer-day is required")
    if any(not isinstance(day, WearerDay) for day in days):
        raise ValueError("wearer_days must contain WearerDay values")
    if type(bootstrap_samples) is not int or bootstrap_samples < 100:
        raise ValueError("bootstrap_samples must be an integer of at least 100")
    if type(seed) is not int or not 0 <= seed <= _MASK64:
        raise ValueError("seed must be an unsigned 64-bit integer")
    if (
        isinstance(confidence_level, bool)
        or not isinstance(confidence_level, (int, float))
        or not isfinite(confidence_level)
        or not 0 < confidence_level < 1
    ):
        raise ValueError("confidence_level must be between 0 and 1")

    seen_days: set[tuple[str, str]] = set()
    clusters: dict[str, list[WearerDay]] = {}
    for day in days:
        key = (day.wearer_id, day.day_id)
        if key in seen_days:
            raise ValueError(f"duplicate wearer-day: {key}")
        seen_days.add(key)
        clusters.setdefault(day.wearer_id, []).append(day)

    total_true = sum(day.true_events for day in days)
    total_detected = sum(day.detected_events for day in days)
    total_false = sum(day.false_alarms for day in days)
    exposure_wearer_days = sum(day.exposure_hours for day in days) / 24.0
    all_latencies = tuple(
        latency for day in days for latency in day.latencies_ms
    )

    sensitivity = total_detected / total_true if total_true else None
    false_alarm_rate = total_false / exposure_wearer_days
    median_latency = median(all_latencies) if all_latencies else None
    p95_latency = _quantile(all_latencies, 0.95) if all_latencies else None

    wearer_ids = tuple(clusters)
    rng = _BootstrapRng(seed)
    sensitivity_samples: list[float] = []
    false_alarm_samples: list[float] = []
    median_latency_samples: list[float] = []

    for _ in range(bootstrap_samples):
        sampled_days = [
            day
            for _ in wearer_ids
            for day in clusters[wearer_ids[rng.randbelow(len(wearer_ids))]]
        ]
        sample_true = sum(day.true_events for day in sampled_days)
        sample_detected = sum(day.detected_events for day in sampled_days)
        sample_false = sum(day.false_alarms for day in sampled_days)
        sample_exposure = sum(day.exposure_hours for day in sampled_days) / 24.0

        if sample_true:
            sensitivity_samples.append(sample_detected / sample_true)
        false_alarm_samples.append(sample_false / sample_exposure)

        sample_latencies = tuple(
            latency for day in sampled_days for latency in day.latencies_ms
        )
        if sample_latencies:
            median_latency_samples.append(median(sample_latencies))

    sensitivity_interval = _interval(sensitivity_samples, confidence_level)
    false_alarm_interval = _interval(false_alarm_samples, confidence_level)
    latency_interval = _interval(median_latency_samples, confidence_level)
    if false_alarm_interval is None:
        raise RuntimeError("false-alarm bootstrap produced no replicates")

    return MetricsReport(
        source_kind="synthetic",
        validation_scope=_VALIDATION_SCOPE,
        physiological_accuracy_claims_allowed=False,
        wearer_day_records=len(days),
        unique_wearers=len(wearer_ids),
        exposure_wearer_days=exposure_wearer_days,
        true_events=total_true,
        detected_events=total_detected,
        false_alarms=total_false,
        event_sensitivity=sensitivity,
        event_sensitivity_ci95=sensitivity_interval,
        false_alarms_per_wearer_day=false_alarm_rate,
        false_alarm_rate_ci95=false_alarm_interval,
        median_latency_ms=median_latency,
        p95_latency_ms=p95_latency,
        median_latency_ci95=latency_interval,
        confidence_level=float(confidence_level),
        confidence_interval_method="wearer-cluster percentile bootstrap",
        bootstrap_samples=bootstrap_samples,
        seed=seed,
    )
