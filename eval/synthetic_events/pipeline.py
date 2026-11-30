"""Deterministic synthetic-only event evaluation.

All generated values are arbitrary software fixtures, not physiological signals.
Detector adapters receive Frame tuples only; ground truth is a separate object.
"""

from __future__ import annotations

import hashlib
import json
import math
import platform
import re
from dataclasses import asdict, dataclass
from statistics import median
from typing import Any, Protocol, Sequence

_MASK64 = 0xFFFFFFFFFFFFFFFF
_NONZERO_SEED = 0x9E3779B97F4A7C15
_MULTIPLIER = 0x2545F4914F6CDD1D
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_LABELS = {"positive", "negative", "ambiguous"}
_STATUSES = {"valid", "missing", "stale", "fault"}
_SCENARIO_VERSION = "1.0.0"
_MANIFEST_SCHEMA = "synthetic-event-evaluation-v1"


@dataclass(frozen=True)
class EventInterval:
    """Inclusive synthetic event interval in frame-sequence coordinates."""

    event_id: str
    start_sequence: int
    end_sequence: int


@dataclass(frozen=True)
class ScenarioDefinition:
    """Versioned fixture recipe; intervals are ground-truth inputs only."""

    scenario_id: str
    label: str
    frame_count: int
    timestamp_step_us: int
    event_intervals: tuple[EventInterval, ...] = ()
    frame_status: str = "valid"
    version: str = _SCENARIO_VERSION

    def __post_init__(self) -> None:
        if not isinstance(self.scenario_id, str) or not self.scenario_id.strip():
            raise ValueError("scenario_id must be non-empty")
        if self.label not in _LABELS:
            raise ValueError("label must be positive, negative, or ambiguous")
        if type(self.frame_count) is not int or not 2 <= self.frame_count <= 100_000:
            raise ValueError("frame_count must be between 2 and 100000")
        if type(self.timestamp_step_us) is not int or self.timestamp_step_us <= 0:
            raise ValueError("timestamp_step_us must be a positive integer")
        if (self.frame_count - 1) * self.timestamp_step_us > _MASK64:
            raise ValueError("scenario timestamps exceed the unsigned 64-bit range")
        if self.frame_status not in _STATUSES:
            raise ValueError("frame_status is not supported")
        if not self.version or not self.version.strip():
            raise ValueError("scenario version must be non-empty")
        if self.version != _SCENARIO_VERSION:
            raise ValueError(f"scenario version must be {_SCENARIO_VERSION}")
        if not isinstance(self.event_intervals, tuple):
            raise ValueError("event_intervals must be an immutable tuple")
        if any(not isinstance(item, EventInterval) for item in self.event_intervals):
            raise ValueError("event_intervals must contain only EventInterval values")
        if self.label == "positive" and not self.event_intervals:
            raise ValueError("positive scenarios require at least one event interval")
        if self.label == "negative" and self.event_intervals:
            raise ValueError("negative scenarios cannot contain event intervals")
        seen: set[str] = set()
        previous_end = -1
        for interval in self.event_intervals:
            if (
                not isinstance(interval.event_id, str)
                or not interval.event_id.strip()
                or interval.event_id in seen
            ):
                raise ValueError("event IDs must be non-empty and unique per scenario")
            if (
                type(interval.start_sequence) is not int
                or type(interval.end_sequence) is not int
                or interval.start_sequence < 0
                or interval.end_sequence < interval.start_sequence
                or interval.end_sequence >= self.frame_count
            ):
                raise ValueError("event interval is outside the scenario frame range")
            if interval.start_sequence <= previous_end:
                raise ValueError("event intervals must be ordered and non-overlapping")
            seen.add(interval.event_id)
            previous_end = interval.end_sequence


@dataclass(frozen=True)
class Frame:
    """Synthetic raw-count frame; deliberately contains no labels or event IDs."""

    sequence: int
    timestamp_us: int
    axes: tuple[int, int, int]
    status: str


@dataclass(frozen=True)
class GroundTruthEvent:
    """Independent expected event record, never passed to a detector adapter."""

    event_id: str
    start_us: int
    end_us: int


@dataclass(frozen=True)
class ScenarioOutput:
    """Separate detector input and ground-truth output for one scenario."""

    scenario_id: str
    label: str
    frame_status: str
    timestamp_step_us: int
    frames: tuple[Frame, ...]
    ground_truth: tuple[GroundTruthEvent, ...]


@dataclass(frozen=True)
class Prediction:
    """Generic motion/impact candidate interval; not a confirmed-fall label."""

    start_us: int
    end_us: int

    def __post_init__(self) -> None:
        if type(self.start_us) is not int or type(self.end_us) is not int:
            raise ValueError("prediction timestamps must be integers")
        if self.start_us < 0 or self.end_us < self.start_us:
            raise ValueError("prediction interval is invalid")


@dataclass(frozen=True)
class DetectorMetadata:
    """Explicit adapter registration, declared source identity, and configuration."""

    detector_id: str
    version: str
    source_sha: str
    classification: str
    configuration: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if (
            not isinstance(self.detector_id, str) or not self.detector_id.strip()
            or not isinstance(self.version, str) or not self.version.strip()
        ):
            raise ValueError("detector ID and version must be non-empty")
        if not _COMMIT.fullmatch(self.source_sha):
            raise ValueError("detector source_sha must be a full lowercase commit SHA")
        if self.classification not in {"test-only", "research-only"}:
            raise ValueError("detector classification must be test-only or research-only")
        if not isinstance(self.configuration, tuple):
            raise ValueError("detector configuration must be an immutable tuple")
        keys: set[str] = set()
        for item in self.configuration:
            if (
                not isinstance(item, tuple) or len(item) != 2
                or not all(isinstance(part, str) and part.strip() for part in item)
                or item[0] in keys
            ):
                raise ValueError("detector configuration contains an invalid or duplicate key")
            keys.add(item[0])
        if tuple(sorted(self.configuration)) != self.configuration:
            raise ValueError("detector configuration must be sorted canonically")


class DetectorAdapter(Protocol):
    """The adapter contract exposes raw frames only, never scenario labels."""

    metadata: DetectorMetadata

    def detect(self, frames: tuple[Frame, ...]) -> Sequence[Prediction]:
        """Return generic candidate intervals from raw synthetic frames."""


@dataclass(frozen=True)
class ScenarioEvaluation:
    """Replayable record for one scenario, including detector output and matching."""

    definition: ScenarioDefinition
    seed: int
    frames: tuple[Frame, ...]
    ground_truth: tuple[GroundTruthEvent, ...]
    predictions: tuple[Prediction, ...]
    matched_pairs: tuple[tuple[int, int], ...]
    excluded_reason: str | None


@dataclass(frozen=True)
class EvaluationReport:
    """Synthetic software-test metrics with replayable scenario records."""

    schema: str
    status: str
    scope: str
    repository_sha: str
    detector_id: str
    detector_version: str
    detector_source_sha: str
    detector_classification: str
    detector_configuration: tuple[tuple[str, str], ...]
    scenario_registry_version: str
    scenario_registry_sha256: str
    python_implementation: str
    python_version: str
    runtime_platform: str
    scenario_results: tuple[ScenarioEvaluation, ...]
    seed: int
    matching_tolerance_us: int
    eligible_positive_events: int
    matched_events: int
    false_candidates: int
    negative_scenario_false_candidates: int
    eligible_scenarios: int
    excluded_scenarios: tuple[tuple[str, str], ...]
    synthetic_exposure_us: int
    eligible_negative_exposure_us: int
    sensitivity: float | None
    false_candidates_per_synthetic_minute: float | None
    median_detection_latency_us: float | None
    p95_detection_latency_us: float | None
    uncertainty_method: str
    physiological_claims_allowed: bool


DEFAULT_SCENARIOS = (
    ScenarioDefinition(
        "positive-single-impact", "positive", 64, 1_000,
        (EventInterval("event-1", 20, 23),),
    ),
    ScenarioDefinition("negative-quiet", "negative", 64, 1_000),
    ScenarioDefinition(
        "ambiguous-overlap", "ambiguous", 64, 1_000,
        (EventInterval("ambiguous-1", 20, 23),),
    ),
    ScenarioDefinition(
        "missing-sensor", "positive", 64, 1_000,
        (EventInterval("missing-event", 20, 23),), "missing",
    ),
    ScenarioDefinition(
        "stale-sensor", "positive", 64, 1_000,
        (EventInterval("stale-event", 20, 23),), "stale",
    ),
    ScenarioDefinition(
        "explicit-fault", "positive", 64, 1_000,
        (EventInterval("fault-event", 20, 23),), "fault",
    ),
)


class _XorShift64Star:
    """Fixed generator independent of Python random-module version changes."""

    def __init__(self, seed: int) -> None:
        self.state = seed if seed else _NONZERO_SEED

    def next_u64(self) -> int:
        value = self.state
        value ^= value >> 12
        value ^= (value << 25) & _MASK64
        value ^= value >> 27
        self.state = value & _MASK64
        return (self.state * _MULTIPLIER) & _MASK64

    def noise(self) -> int:
        return int(self.next_u64() % 201) - 100


def _registry_digest(definitions: Sequence[ScenarioDefinition]) -> str:
    payload = json.dumps(
        [asdict(item) for item in definitions],
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def generate_scenario(definition: ScenarioDefinition, seed: int) -> ScenarioOutput:
    """Generate raw fixture frames and independent ground truth deterministically."""
    if type(seed) is not int or not 0 <= seed <= _MASK64:
        raise ValueError("seed must be an unsigned 64-bit integer")
    rng = _XorShift64Star(seed)
    intervals = tuple(
        (item.start_sequence, item.end_sequence) for item in definition.event_intervals
    )
    frames: list[Frame] = []
    for sequence in range(definition.frame_count):
        axes = [rng.noise(), rng.noise(), rng.noise()]
        if any(start <= sequence <= end for start, end in intervals):
            axes[0] += 6_000
            axes[1] += 6_000
        frames.append(
            Frame(
                sequence=sequence,
                timestamp_us=sequence * definition.timestamp_step_us,
                axes=(axes[0], axes[1], axes[2]),
                status=definition.frame_status,
            )
        )
    ground_truth = tuple(
        GroundTruthEvent(
            event_id=item.event_id,
            start_us=item.start_sequence * definition.timestamp_step_us,
            end_us=item.end_sequence * definition.timestamp_step_us,
        )
        for item in definition.event_intervals
    )
    return ScenarioOutput(
        scenario_id=definition.scenario_id,
        label=definition.label,
        frame_status=definition.frame_status,
        timestamp_step_us=definition.timestamp_step_us,
        frames=tuple(frames),
        ground_truth=ground_truth if definition.label == "positive" else (),
    )


class SyntheticThresholdDetector:
    """Deliberately simple test-only adapter; not a production helmet detector."""

    def __init__(self, source_sha: str, threshold: int = 5_000) -> None:
        if type(threshold) is not int or threshold <= 0:
            raise ValueError("threshold must be a positive integer")
        self.threshold = threshold
        self.metadata = DetectorMetadata(
            detector_id="synthetic-motion-threshold",
            version="1.0.0",
            source_sha=source_sha,
            classification="test-only",
            configuration=(("threshold", str(threshold)),),
        )

    def detect(self, frames: tuple[Frame, ...]) -> tuple[Prediction, ...]:
        predictions: list[Prediction] = []
        start: int | None = None
        last: int | None = None
        for frame in frames:
            active = (
                frame.status == "valid"
                and sum(abs(value) for value in frame.axes) >= self.threshold
            )
            if active:
                if start is None:
                    start = frame.timestamp_us
                last = frame.timestamp_us
            elif start is not None and last is not None:
                predictions.append(Prediction(start, last))
                start = None
                last = None
        if start is not None and last is not None:
            predictions.append(Prediction(start, last))
        return tuple(predictions)


def _match_events(
    expected: tuple[GroundTruthEvent, ...],
    predicted: tuple[Prediction, ...],
    tolerance_us: int,
) -> tuple[tuple[int, int], ...]:
    """Maximum-cardinality deterministic one-to-one onset matching."""
    edges = [
        tuple(
            sorted(
                (
                    index
                    for index, prediction in enumerate(predicted)
                    if abs(prediction.start_us - event.start_us) <= tolerance_us
                ),
                key=lambda index: (
                    abs(predicted[index].start_us - event.start_us),
                    predicted[index].start_us,
                    index,
                ),
            )
        )
        for event in expected
    ]
    prediction_to_event: dict[int, int] = {}

    def assign(event_index: int, seen: set[int]) -> bool:
        for prediction_index in edges[event_index]:
            if prediction_index in seen:
                continue
            seen.add(prediction_index)
            previous = prediction_to_event.get(prediction_index)
            if previous is None or assign(previous, seen):
                prediction_to_event[prediction_index] = event_index
                return True
        return False

    for event_index in range(len(expected)):
        assign(event_index, set())
    return tuple(sorted((event, prediction) for prediction, event in prediction_to_event.items()))


def evaluate(
    definitions: Sequence[ScenarioDefinition],
    detector: DetectorAdapter,
    *,
    seed: int,
    repository_sha: str,
    matching_tolerance_us: int = 5_000,
) -> EvaluationReport:
    """Run a registered detector on eligible frames and compute synthetic metrics.

    Ambiguous and non-valid sensor scenarios are excluded before evaluation.
    Exposure is measured only in synthetic microseconds, never wearer-days.
    """
    if not definitions:
        raise ValueError("at least one scenario definition is required")
    if len({item.scenario_id for item in definitions}) != len(definitions):
        raise ValueError("scenario IDs must be unique in one evaluation")
    if type(seed) is not int or not 0 <= seed <= _MASK64:
        raise ValueError("seed must be an unsigned 64-bit integer")
    if not _COMMIT.fullmatch(repository_sha):
        raise ValueError("repository_sha must be a full lowercase commit SHA")
    if type(matching_tolerance_us) is not int or matching_tolerance_us < 0:
        raise ValueError("matching_tolerance_us must be a non-negative integer")
    metadata = detector.metadata
    if not isinstance(metadata, DetectorMetadata):
        raise ValueError("detector must provide explicit DetectorMetadata")

    eligible_scenarios = 0
    positive_events = 0
    matched_events = 0
    false_candidates = 0
    negative_false_candidates = 0
    exposure_us = 0
    negative_exposure_us = 0
    latencies: list[int] = []
    excluded: list[tuple[str, str]] = []
    scenario_results: list[ScenarioEvaluation] = []

    for index, definition in enumerate(definitions):
        scenario_seed = (seed + index) & _MASK64
        scenario = generate_scenario(definition, scenario_seed)
        excluded_reason = None
        if scenario.label == "ambiguous":
            excluded_reason = "ambiguous-label"
        elif scenario.frame_status != "valid":
            excluded_reason = f"sensor-{scenario.frame_status}"
        if excluded_reason is not None:
            excluded.append((scenario.scenario_id, excluded_reason))
            scenario_results.append(
                ScenarioEvaluation(
                    definition=definition,
                    seed=scenario_seed,
                    frames=scenario.frames,
                    ground_truth=scenario.ground_truth,
                    predictions=(),
                    matched_pairs=(),
                    excluded_reason=excluded_reason,
                )
            )
            continue

        eligible_scenarios += 1
        scenario_exposure_us = len(scenario.frames) * scenario.timestamp_step_us
        exposure_us += scenario_exposure_us
        if scenario.label == "negative":
            negative_exposure_us += scenario_exposure_us
        raw_predictions = tuple(detector.detect(scenario.frames))
        if any(not isinstance(item, Prediction) for item in raw_predictions):
            raise ValueError("detector returned a non-Prediction value")
        if any(
            item.end_us > scenario.frames[-1].timestamp_us
            for item in raw_predictions
        ):
            raise ValueError("detector prediction exceeds scenario time bounds")

        expected = scenario.ground_truth
        pairs = _match_events(expected, raw_predictions, matching_tolerance_us)
        scenario_results.append(
            ScenarioEvaluation(
                definition=definition,
                seed=scenario_seed,
                frames=scenario.frames,
                ground_truth=expected,
                predictions=raw_predictions,
                matched_pairs=pairs,
                excluded_reason=None,
            )
        )
        positive_events += len(expected)
        matched_events += len(pairs)
        scenario_false_candidates = len(raw_predictions) - len(pairs)
        false_candidates += scenario_false_candidates
        if scenario.label == "negative":
            negative_false_candidates += len(raw_predictions)
        for event_index, prediction_index in pairs:
            latencies.append(
                raw_predictions[prediction_index].start_us - expected[event_index].start_us
            )

    if exposure_us <= 0:
        raise ValueError("evaluation has no eligible synthetic exposure")
    sensitivity = matched_events / positive_events if positive_events else None
    false_rate = (
        negative_false_candidates * 60_000_000 / negative_exposure_us
        if negative_exposure_us
        else None
    )
    ordered_latencies = sorted(latencies)
    p95_latency = None
    median_latency = None
    if ordered_latencies:
        median_latency = float(median(ordered_latencies))
        p95_latency = float(
            ordered_latencies[round(0.95 * (len(ordered_latencies) - 1))]
        )

    return EvaluationReport(
        schema=_MANIFEST_SCHEMA,
        status="complete",
        scope="synthetic-software-test-only",
        repository_sha=repository_sha,
        detector_id=metadata.detector_id,
        detector_version=metadata.version,
        detector_source_sha=metadata.source_sha,
        detector_classification=metadata.classification,
        detector_configuration=metadata.configuration,
        scenario_registry_version=_SCENARIO_VERSION,
        scenario_registry_sha256=_registry_digest(definitions),
        python_implementation=platform.python_implementation(),
        python_version=platform.python_version(),
        runtime_platform=platform.platform(),
        scenario_results=tuple(scenario_results),
        seed=seed,
        matching_tolerance_us=matching_tolerance_us,
        eligible_positive_events=positive_events,
        matched_events=matched_events,
        false_candidates=false_candidates,
        negative_scenario_false_candidates=negative_false_candidates,
        eligible_scenarios=eligible_scenarios,
        excluded_scenarios=tuple(sorted(excluded)),
        synthetic_exposure_us=exposure_us,
        eligible_negative_exposure_us=negative_exposure_us,
        sensitivity=sensitivity,
        false_candidates_per_synthetic_minute=false_rate,
        median_detection_latency_us=median_latency,
        p95_detection_latency_us=p95_latency,
        uncertainty_method="not-estimated; deterministic fixtures are not a population sample",
        physiological_claims_allowed=False,
    )


def _validate_scenario_replay(report: EvaluationReport) -> None:
    """Regenerate fixtures and recompute all aggregates from retained event records."""
    if not isinstance(report.scenario_results, tuple) or not report.scenario_results:
        raise ValueError("manifest requires immutable per-scenario replay records")

    definitions: list[ScenarioDefinition] = []
    scenario_ids: set[str] = set()
    excluded: list[tuple[str, str]] = []
    eligible_scenarios = 0
    positive_events = 0
    matched_events = 0
    false_candidates = 0
    negative_false_candidates = 0
    exposure_us = 0
    negative_exposure_us = 0
    latencies: list[int] = []

    for index, result in enumerate(report.scenario_results):
        if not isinstance(result, ScenarioEvaluation):
            raise ValueError("scenario replay record has an invalid type")
        definition = result.definition
        if not isinstance(definition, ScenarioDefinition):
            raise ValueError("scenario replay record has an invalid definition")
        if definition.scenario_id in scenario_ids:
            raise ValueError("scenario replay contains duplicate scenario IDs")
        scenario_ids.add(definition.scenario_id)
        definitions.append(definition)

        expected_seed = (report.seed + index) & _MASK64
        if type(result.seed) is not int or result.seed != expected_seed:
            raise ValueError("scenario replay seed does not match the registered sequence")
        generated = generate_scenario(definition, result.seed)
        if (
            not isinstance(result.frames, tuple)
            or not isinstance(result.ground_truth, tuple)
            or not isinstance(result.predictions, tuple)
            or not isinstance(result.matched_pairs, tuple)
        ):
            raise ValueError("scenario replay records must use immutable tuples")
        if result.frames != generated.frames or result.ground_truth != generated.ground_truth:
            raise ValueError("scenario replay mismatch: generated frames or ground truth changed")

        expected_exclusion = None
        if generated.label == "ambiguous":
            expected_exclusion = "ambiguous-label"
        elif generated.frame_status != "valid":
            expected_exclusion = f"sensor-{generated.frame_status}"

        if expected_exclusion is not None:
            if result.excluded_reason != expected_exclusion:
                raise ValueError("scenario replay exclusion reason is inconsistent")
            if result.predictions or result.matched_pairs:
                raise ValueError("excluded scenarios cannot contain detector predictions or matches")
            excluded.append((generated.scenario_id, expected_exclusion))
            continue

        if result.excluded_reason is not None:
            raise ValueError("eligible scenario cannot declare an exclusion reason")
        if any(not isinstance(item, Prediction) for item in result.predictions):
            raise ValueError("scenario replay contains an invalid detector prediction")
        if any(
            item.end_us > generated.frames[-1].timestamp_us
            for item in result.predictions
        ):
            raise ValueError("scenario replay prediction exceeds scenario time bounds")
        expected_pairs = _match_events(
            generated.ground_truth, result.predictions, report.matching_tolerance_us
        )
        if result.matched_pairs != expected_pairs:
            raise ValueError("scenario replay matching decisions are inconsistent")

        eligible_scenarios += 1
        scenario_exposure_us = len(generated.frames) * generated.timestamp_step_us
        exposure_us += scenario_exposure_us
        positive_events += len(generated.ground_truth)
        matched_events += len(expected_pairs)
        false_candidates += len(result.predictions) - len(expected_pairs)
        if generated.label == "negative":
            negative_exposure_us += scenario_exposure_us
            negative_false_candidates += len(result.predictions)
        for event_index, prediction_index in expected_pairs:
            latencies.append(
                result.predictions[prediction_index].start_us
                - generated.ground_truth[event_index].start_us
            )

    if _registry_digest(definitions) != report.scenario_registry_sha256:
        raise ValueError("scenario replay registry digest is inconsistent")
    if tuple(sorted(excluded)) != report.excluded_scenarios:
        raise ValueError("scenario replay exclusions are inconsistent")
    expected_counts = (
        eligible_scenarios,
        positive_events,
        matched_events,
        false_candidates,
        negative_false_candidates,
        exposure_us,
        negative_exposure_us,
    )
    reported_counts = (
        report.eligible_scenarios,
        report.eligible_positive_events,
        report.matched_events,
        report.false_candidates,
        report.negative_scenario_false_candidates,
        report.synthetic_exposure_us,
        report.eligible_negative_exposure_us,
    )
    if expected_counts != reported_counts:
        raise ValueError("scenario replay aggregates do not match the report")

    expected_sensitivity = matched_events / positive_events if positive_events else None
    expected_false_rate = (
        negative_false_candidates * 60_000_000 / negative_exposure_us
        if negative_exposure_us else None
    )
    ordered_latencies = sorted(latencies)
    expected_median = float(median(ordered_latencies)) if ordered_latencies else None
    expected_p95 = (
        float(ordered_latencies[round(0.95 * (len(ordered_latencies) - 1))])
        if ordered_latencies else None
    )
    for field, actual, expected in (
        ("sensitivity", report.sensitivity, expected_sensitivity),
        ("false-candidate rate", report.false_candidates_per_synthetic_minute, expected_false_rate),
        ("median latency", report.median_detection_latency_us, expected_median),
        ("p95 latency", report.p95_detection_latency_us, expected_p95),
    ):
        if actual is None or expected is None:
            if actual is not expected:
                raise ValueError(f"scenario replay {field} does not match the report")
        elif (
            isinstance(actual, bool) or not isinstance(actual, (int, float))
            or not math.isfinite(actual)
            or not math.isclose(actual, expected, rel_tol=0, abs_tol=1e-12)
        ):
            raise ValueError(f"scenario replay {field} does not match the report")


def _validate_report(report: EvaluationReport) -> None:
    """Reject forged or internally inconsistent report objects before hashing."""
    if not isinstance(report, EvaluationReport):
        raise ValueError("manifest requires an EvaluationReport")
    if report.schema != _MANIFEST_SCHEMA or report.scope != "synthetic-software-test-only":
        raise ValueError("manifest schema or claim scope is not recognized")
    if not all(
        isinstance(value, str) and value.strip()
        for value in (
            report.python_implementation, report.python_version, report.runtime_platform
        )
    ):
        raise ValueError("manifest requires Python and runtime toolchain provenance")
    if not isinstance(report.detector_configuration, tuple):
        raise ValueError("manifest detector configuration must be immutable")
    config_keys: set[str] = set()
    for item in report.detector_configuration:
        if (
            not isinstance(item, tuple) or len(item) != 2
            or not all(isinstance(part, str) and part.strip() for part in item)
            or item[0] in config_keys
        ):
            raise ValueError("manifest detector configuration is invalid")
        config_keys.add(item[0])
    if tuple(sorted(report.detector_configuration)) != report.detector_configuration:
        raise ValueError("manifest detector configuration must be sorted canonically")
    if report.status != "complete":
        raise ValueError("incomplete runs cannot produce claims-eligible manifests")
    if (
        not isinstance(report.repository_sha, str)
        or not _COMMIT.fullmatch(report.repository_sha)
    ):
        raise ValueError("manifest requires an exact evaluated repository SHA")
    if (
        not isinstance(report.detector_source_sha, str)
        or not _COMMIT.fullmatch(report.detector_source_sha)
    ):
        raise ValueError("manifest requires an exact detector source SHA")
    if (
        not isinstance(report.scenario_registry_sha256, str)
        or not _SHA256.fullmatch(report.scenario_registry_sha256)
    ):
        raise ValueError("manifest requires a scenario registry SHA-256")
    if report.scenario_registry_version != _SCENARIO_VERSION:
        raise ValueError("manifest scenario registry version is not recognized")
    if (
        not isinstance(report.detector_id, str) or not report.detector_id.strip()
        or not isinstance(report.detector_version, str)
        or not report.detector_version.strip()
        or not isinstance(report.detector_classification, str)
        or report.detector_classification not in {"test-only", "research-only"}
    ):
        raise ValueError("manifest detector metadata is invalid")
    if type(report.seed) is not int or not 0 <= report.seed <= _MASK64:
        raise ValueError("manifest seed must be an unsigned 64-bit integer")
    if (
        type(report.matching_tolerance_us) is not int
        or report.matching_tolerance_us < 0
    ):
        raise ValueError("manifest matching tolerance must be a non-negative integer")

    counts = (
        "eligible_positive_events", "matched_events", "false_candidates",
        "negative_scenario_false_candidates", "eligible_scenarios",
        "synthetic_exposure_us", "eligible_negative_exposure_us",
    )
    for field in counts:
        value = getattr(report, field)
        if type(value) is not int or value < 0:
            raise ValueError(f"manifest {field} must be a non-negative integer")
    if report.eligible_scenarios <= 0 or report.synthetic_exposure_us <= 0:
        raise ValueError("manifest requires eligible scenarios and exposure")
    if report.matched_events > report.eligible_positive_events:
        raise ValueError("matched events cannot exceed eligible positive events")
    if report.negative_scenario_false_candidates > report.false_candidates:
        raise ValueError("negative false candidates cannot exceed all false candidates")
    if report.eligible_negative_exposure_us > report.synthetic_exposure_us:
        raise ValueError("negative exposure cannot exceed total eligible exposure")

    if not isinstance(report.excluded_scenarios, tuple):
        raise ValueError("manifest exclusions must be an immutable tuple")
    excluded_ids: set[str] = set()
    for item in report.excluded_scenarios:
        if (
            not isinstance(item, tuple) or len(item) != 2
            or not all(isinstance(part, str) and part.strip() for part in item)
            or item[0] in excluded_ids
        ):
            raise ValueError("manifest exclusions contain an invalid or duplicate entry")
        excluded_ids.add(item[0])

    expected_sensitivity = (
        report.matched_events / report.eligible_positive_events
        if report.eligible_positive_events else None
    )
    if expected_sensitivity is None:
        if report.sensitivity is not None or report.matched_events:
            raise ValueError("sensitivity must be absent when no positive events are eligible")
    elif (
        isinstance(report.sensitivity, bool)
        or not isinstance(report.sensitivity, (int, float))
        or not math.isfinite(report.sensitivity)
        or not math.isclose(
            report.sensitivity, expected_sensitivity, rel_tol=0, abs_tol=1e-12
        )
    ):
        raise ValueError("sensitivity is inconsistent with the event counts")

    expected_false_rate = (
        report.negative_scenario_false_candidates * 60_000_000
        / report.eligible_negative_exposure_us
        if report.eligible_negative_exposure_us else None
    )
    if expected_false_rate is None:
        if report.false_candidates_per_synthetic_minute is not None:
            raise ValueError("false-candidate rate must be absent without negative exposure")
        if report.negative_scenario_false_candidates:
            raise ValueError("negative false candidates require negative exposure")
    elif (
        isinstance(report.false_candidates_per_synthetic_minute, bool)
        or not isinstance(report.false_candidates_per_synthetic_minute, (int, float))
        or not math.isfinite(report.false_candidates_per_synthetic_minute)
        or not math.isclose(
            report.false_candidates_per_synthetic_minute,
            expected_false_rate,
            rel_tol=0,
            abs_tol=1e-12,
        )
    ):
        raise ValueError("false-candidate rate is inconsistent with its denominator")

    latency_values = (report.median_detection_latency_us, report.p95_detection_latency_us)
    if report.matched_events == 0:
        if any(value is not None for value in latency_values):
            raise ValueError("latency must be absent when no events were matched")
    elif any(
        isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
        for value in latency_values
    ):
        raise ValueError("latency summaries must be finite when events were matched")
    elif report.median_detection_latency_us > report.p95_detection_latency_us:
        raise ValueError("median latency cannot exceed p95 latency")

    if (
        report.uncertainty_method
        != "not-estimated; deterministic fixtures are not a population sample"
    ):
        raise ValueError("manifest uncertainty method is not recognized")
    if report.physiological_claims_allowed is not False:
        raise ValueError("synthetic event evaluation cannot authorize physiological claims")
    _validate_scenario_replay(report)


def build_manifest(report: EvaluationReport) -> dict[str, Any]:
    """Create a hash-bound manifest only for a complete, provenance-valid run."""
    _validate_report(report)
    payload: dict[str, Any] = {
        "schema": report.schema,
        "run_status": report.status,
        "claim_scope": report.scope,
        "claims_eligible_for_synthetic_software_tests": True,
        "physiological_claims_allowed": False,
        "repository_sha": report.repository_sha,
        "detector": {
            "id": report.detector_id,
            "version": report.detector_version,
            "source_sha": report.detector_source_sha,
            "classification": report.detector_classification,
            "configuration": report.detector_configuration,
        },
        "scenario_registry": {
            "version": report.scenario_registry_version,
            "sha256": report.scenario_registry_sha256,
        },
        "toolchain": {
            "python_implementation": report.python_implementation,
            "python_version": report.python_version,
            "runtime_platform": report.runtime_platform,
        },
        "scenario_results": [asdict(item) for item in report.scenario_results],
        "source_identifiers_attested": False,
        "provenance_status": "declared-identifiers-and-replayed-fixtures-not-source-attested",
        "seed": report.seed,
        "metric_policy": {
            "matching": "maximum-cardinality one-to-one onset matching",
            "matching_tolerance_us": report.matching_tolerance_us,
            "negative_exposure_unit": "synthetic_microseconds",
            "negative_scenario_false_candidates": report.negative_scenario_false_candidates,
            "uncertainty_method": report.uncertainty_method,
        },
        "results": asdict(report),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload["manifest_sha256"] = hashlib.sha256(canonical).hexdigest()
    return payload
