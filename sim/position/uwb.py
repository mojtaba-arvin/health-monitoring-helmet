"""Deterministic UWB ranging fixtures in an explicit site-local coordinate frame.

All outputs are synthetic software evidence. Ground truth is kept separate from
reported ranges and is never serialized as a device measurement.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
import json
import math
from typing import Any

from sim.signals.model import InputStatus

_MASK64 = (1 << 64) - 1
_MAX_FRAMES = 4096
_MIN_ANCHORS = 4
_MAX_ANCHORS = 8
_EPSILON = 1.0e-9
_NON_RANGE_STATUSES = {
    InputStatus.MISSING,
    InputStatus.INVALID,
    InputStatus.FAULT,
    InputStatus.TRANSPORT_FAULT,
    InputStatus.DEVICE_FAULT,
    InputStatus.FIFO_OVERRUN,
}


class UwbRangeQuality(str, Enum):
    """Range propagation classification; not a calibrated channel metric."""

    LINE_OF_SIGHT = "line_of_sight"
    NON_LINE_OF_SIGHT = "non_line_of_sight"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class UwbAnchor:
    """Fixed anchor coordinate in a declared local Cartesian frame."""

    anchor_id: str
    x_m: float
    y_m: float
    zone_id: int
    floor: int
    coordinate_frame_id: str


@dataclass(frozen=True, slots=True)
class UwbTagPoint:
    """Synthetic tag ground-truth point; never a reported measurement."""

    x_m: float
    y_m: float


@dataclass(frozen=True, slots=True)
class UwbFaultInjection:
    """Explicit per-frame/per-anchor status override."""

    frame_index: int
    anchor_id: str
    status: InputStatus


@dataclass(frozen=True, slots=True)
class UwbSimulationConfig:
    """Bounded deterministic simulation configuration."""

    seed: int
    anchors: tuple[UwbAnchor, ...]
    tag_path: tuple[UwbTagPoint, ...]
    start_timestamp_us: int = 1_750_000_000_000_000
    timestamp_step_us: int = 100_000
    range_noise_bound_m: float = 0.08
    nlos_bias_m: float = 1.5
    nlos_anchor_ids: tuple[str, ...] = ()
    faults: tuple[UwbFaultInjection, ...] = ()
    configuration_id: int = 1
    max_range_m: float = 100.0

    def __post_init__(self) -> None:
        _validate_config(self)


@dataclass(frozen=True, slots=True)
class UwbRangeMeasurement:
    """Reported range sample with explicit quality, status, and provenance."""

    anchor_id: str
    range_m: float | None
    quality: UwbRangeQuality
    status: InputStatus
    timestamp_us: int
    sequence: int
    source: str = "SIMULATED"
    evidence_class: str = "synthetic"


@dataclass(frozen=True, slots=True)
class UwbGroundTruth:
    """Synthetic local tag position, separate from the reported measurements."""

    x_m: float
    y_m: float
    zone_id: int
    floor: int
    coordinate_frame_id: str
    timestamp_us: int


@dataclass(frozen=True, slots=True)
class UwbFrame:
    """One synchronized range frame and separately held synthetic ground truth."""

    sequence: int
    timestamp_us: int
    configuration_id: int
    zone_id: int
    floor: int
    coordinate_frame_id: str
    measurements: tuple[UwbRangeMeasurement, ...]
    ground_truth: UwbGroundTruth


@dataclass(frozen=True, slots=True)
class UwbSimulation:
    """Complete deterministic fixture with explicit synthetic provenance."""

    seed: int
    configuration_id: int
    frames: tuple[UwbFrame, ...]
    source: str = "SIMULATED"
    evidence_class: str = "synthetic"
    physical_accuracy_claim: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "seed": self.seed,
            "configuration_id": self.configuration_id,
            "source": self.source,
            "evidence_class": self.evidence_class,
            "physical_accuracy_claim": self.physical_accuracy_claim,
            "frames": [
                {
                    "sequence": frame.sequence,
                    "timestamp_us": frame.timestamp_us,
                    "configuration_id": frame.configuration_id,
                    "coordinate_frame_id": frame.coordinate_frame_id,
                    "zone_id": frame.zone_id,
                    "floor": frame.floor,
                    "measurements": [_measurement_dict(item) for item in frame.measurements],
                }
                for frame in self.frames
            ],
            "ground_truth": [
                asdict(frame.ground_truth) for frame in self.frames
            ],
        }


class _XorShift64Star:
    """Small deterministic PRNG with no platform-dependent global state."""

    def __init__(self, seed: int) -> None:
        self.state = seed & _MASK64
        if self.state == 0:
            self.state = 0x9E3779B97F4A7C15

    def next_u64(self) -> int:
        value = self.state
        value ^= value >> 12
        value ^= (value << 25) & _MASK64
        value ^= value >> 27
        self.state = value & _MASK64
        return (value * 0x2545F4914F6CDD1D) & _MASK64

    def uniform(self) -> float:
        return ((self.next_u64() >> 11) + 0.5) / (1 << 53)


def _validate_anchor_geometry(anchors: tuple[UwbAnchor, ...]) -> None:
    if not _MIN_ANCHORS <= len(anchors) <= _MAX_ANCHORS:
        raise ValueError("UWB anchor count must be between four and eight")
    first = anchors[0]
    if not first.anchor_id or not first.coordinate_frame_id or first.zone_id <= 0:
        raise ValueError("anchor identity, coordinate frame, and zone are required")
    seen_ids: set[str] = set()
    seen_positions: set[tuple[float, float]] = set()
    for anchor in anchors:
        if not anchor.anchor_id or not anchor.coordinate_frame_id:
            raise ValueError("anchor identity and coordinate frame are required")
        if type(anchor.zone_id) is not int or anchor.zone_id <= 0:
            raise ValueError("zone_id must be a positive integer")
        if type(anchor.floor) is not int:
            raise ValueError("floor must be an integer")
        if not math.isfinite(anchor.x_m) or not math.isfinite(anchor.y_m):
            raise ValueError("anchor coordinates must be finite")
        if anchor.anchor_id in seen_ids:
            raise ValueError(f"duplicate UWB anchor id: {anchor.anchor_id}")
        if (anchor.x_m, anchor.y_m) in seen_positions:
            raise ValueError("UWB anchors must not share a local coordinate")
        if anchor.zone_id != first.zone_id or anchor.floor != first.floor:
            raise ValueError("all UWB anchors must share one zone and floor")
        if anchor.coordinate_frame_id != first.coordinate_frame_id:
            raise ValueError("all UWB anchors must share one coordinate frame")
        seen_ids.add(anchor.anchor_id)
        seen_positions.add((anchor.x_m, anchor.y_m))

    non_collinear = False
    for i, first_anchor in enumerate(anchors):
        for j in range(i + 1, len(anchors)):
            for k in range(j + 1, len(anchors)):
                second_anchor = anchors[j]
                third_anchor = anchors[k]
                area_twice = (
                    (second_anchor.x_m - first_anchor.x_m)
                    * (third_anchor.y_m - first_anchor.y_m)
                    - (second_anchor.y_m - first_anchor.y_m)
                    * (third_anchor.x_m - first_anchor.x_m)
                )
                if abs(area_twice) > _EPSILON:
                    non_collinear = True
    if not non_collinear:
        raise ValueError("UWB anchor geometry is collinear")


def _validate_config(config: UwbSimulationConfig) -> None:
    if type(config.seed) is not int or not 0 <= config.seed <= _MASK64:
        raise ValueError("seed must be an unsigned 64-bit integer")
    _validate_anchor_geometry(config.anchors)
    if not 1 <= len(config.tag_path) <= _MAX_FRAMES:
        raise ValueError("tag_path must contain between one and 4096 frames")
    if type(config.start_timestamp_us) is not int or config.start_timestamp_us < 0:
        raise ValueError("start_timestamp_us must be non-negative")
    if type(config.timestamp_step_us) is not int or config.timestamp_step_us <= 0:
        raise ValueError("timestamp_step_us must be positive")
    final_timestamp = config.start_timestamp_us + (len(config.tag_path) - 1) * config.timestamp_step_us
    if final_timestamp > _MASK64:
        raise ValueError("generated timestamps exceed the unsigned 64-bit range")
    if type(config.configuration_id) is not int or not 1 <= config.configuration_id <= 0xFFFFFFFF:
        raise ValueError("configuration_id must be a non-zero u32")
    if not math.isfinite(config.range_noise_bound_m) or config.range_noise_bound_m < 0:
        raise ValueError("range_noise_bound_m must be finite and non-negative")
    if not math.isfinite(config.nlos_bias_m) or config.nlos_bias_m < 0:
        raise ValueError("nlos_bias_m must be finite and non-negative")
    if not math.isfinite(config.max_range_m) or config.max_range_m <= 0:
        raise ValueError("max_range_m must be finite and positive")
    for point in config.tag_path:
        if not math.isfinite(point.x_m) or not math.isfinite(point.y_m):
            raise ValueError("tag path coordinates must be finite")
    anchor_ids = {anchor.anchor_id for anchor in config.anchors}
    if len(set(config.nlos_anchor_ids)) != len(config.nlos_anchor_ids):
        raise ValueError("nlos_anchor_ids must be unique")
    if not set(config.nlos_anchor_ids).issubset(anchor_ids):
        raise ValueError("nlos_anchor_ids must refer to configured anchors")
    for point in config.tag_path:
        for anchor in config.anchors:
            if math.hypot(point.x_m - anchor.x_m, point.y_m - anchor.y_m) > config.max_range_m:
                raise ValueError("tag path exceeds the configured maximum range")
    seen_faults: set[tuple[int, str]] = set()
    for fault in config.faults:
        if type(fault.frame_index) is not int or not 0 <= fault.frame_index < len(config.tag_path):
            raise ValueError("fault frame_index is outside tag_path")
        if fault.anchor_id not in anchor_ids:
            raise ValueError("fault refers to an unknown anchor")
        if not isinstance(fault.status, InputStatus) or fault.status == InputStatus.VALID:
            raise ValueError("fault status must be a non-valid InputStatus")
        key = (fault.frame_index, fault.anchor_id)
        if key in seen_faults:
            raise ValueError("duplicate fault injection for one frame/anchor")
        seen_faults.add(key)


def _measurement_dict(item: UwbRangeMeasurement) -> dict[str, Any]:
    return {
        "anchor_id": item.anchor_id,
        "range_m": item.range_m,
        "quality": item.quality.value,
        "status": item.status.value,
        "timestamp_us": item.timestamp_us,
        "sequence": item.sequence,
        "source": item.source,
        "evidence_class": item.evidence_class,
    }


def generate_uwb(config: UwbSimulationConfig) -> UwbSimulation:
    """Generate bounded, repeatable UWB ranges with explicit LOS/NLOS/fault labels."""
    _validate_config(config)
    rng = _XorShift64Star(config.seed)
    first_anchor = config.anchors[0]
    faults = {(fault.frame_index, fault.anchor_id): fault.status for fault in config.faults}
    frames: list[UwbFrame] = []

    for frame_index, point in enumerate(config.tag_path):
        timestamp_us = config.start_timestamp_us + frame_index * config.timestamp_step_us
        measurements: list[UwbRangeMeasurement] = []
        for anchor in config.anchors:
            # Consume both draws for every anchor/frame so injected faults do not
            # change the random stream for later observations.
            noise = (2.0 * rng.uniform() - 1.0) * config.range_noise_bound_m
            nlos_multiplier = 0.75 + 0.5 * rng.uniform()
            quality = (
                UwbRangeQuality.NON_LINE_OF_SIGHT
                if anchor.anchor_id in config.nlos_anchor_ids
                else UwbRangeQuality.LINE_OF_SIGHT
            )
            distance = math.hypot(point.x_m - anchor.x_m, point.y_m - anchor.y_m)
            bias = config.nlos_bias_m * nlos_multiplier if quality == UwbRangeQuality.NON_LINE_OF_SIGHT else 0.0
            observed_range = max(0.01, distance + noise + bias)
            status = faults.get((frame_index, anchor.anchor_id), InputStatus.VALID)
            if observed_range > config.max_range_m:
                status = InputStatus.INVALID
            range_value = (
                observed_range
                if status in {InputStatus.VALID, InputStatus.STALE}
                else None
            )
            measurements.append(
                UwbRangeMeasurement(
                    anchor_id=anchor.anchor_id,
                    range_m=range_value,
                    quality=quality,
                    status=status,
                    timestamp_us=timestamp_us,
                    sequence=frame_index,
                )
            )

        ground_truth = UwbGroundTruth(
            x_m=point.x_m,
            y_m=point.y_m,
            zone_id=first_anchor.zone_id,
            floor=first_anchor.floor,
            coordinate_frame_id=first_anchor.coordinate_frame_id,
            timestamp_us=timestamp_us,
        )
        frames.append(
            UwbFrame(
                sequence=frame_index,
                timestamp_us=timestamp_us,
                configuration_id=config.configuration_id,
                zone_id=first_anchor.zone_id,
                floor=first_anchor.floor,
                coordinate_frame_id=first_anchor.coordinate_frame_id,
                measurements=tuple(measurements),
                ground_truth=ground_truth,
            )
        )

    return UwbSimulation(
        seed=config.seed,
        configuration_id=config.configuration_id,
        frames=tuple(frames),
    )


def serialize_uwb_frame(frame: UwbFrame) -> str:
    """Serialize reported ranges only; synthetic ground truth stays separate."""
    payload = {
        "schema_version": 1,
        "sequence": frame.sequence,
        "timestamp_us": frame.timestamp_us,
        "configuration_id": frame.configuration_id,
        "coordinate_frame_id": frame.coordinate_frame_id,
        "zone_id": frame.zone_id,
        "floor": frame.floor,
        "source": "SIMULATED",
        "evidence_class": "synthetic",
        "physical_accuracy_claim": False,
        "measurements": [_measurement_dict(item) for item in frame.measurements],
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
