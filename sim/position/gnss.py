"""Seeded GNSS path and fix-quality simulation for software verification.

This module produces synthetic positions only. It is not a GNSS receiver,
does not model a certified accuracy distribution, and cannot establish a
physical location, receiver specification, or field-performance claim.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from enum import Enum

from sim.signals.model import InputStatus

_MASK64 = 0xFFFFFFFFFFFFFFFF
_NONZERO_SEED = 0x9E3779B97F4A7C15
_MULTIPLIER = 0x2545F4914F6CDD1D
_EARTH_RADIUS_M = 6_378_137.0
_MAX_FRAMES = 4096
_FAULT_STATUSES = {
    InputStatus.FAULT,
    InputStatus.MISSING,
    InputStatus.STALE,
    InputStatus.INVALID,
    InputStatus.TRANSPORT_FAULT,
    InputStatus.DEVICE_FAULT,
    InputStatus.FIFO_OVERRUN,
    InputStatus.SATURATED,
}


class FixType(str, Enum):
    """Synthetic receiver fix class; not a claim about a physical receiver."""

    NO_FIX = "no_fix"
    TWO_D = "2d"
    THREE_D = "3d"


@dataclass(frozen=True)
class GnssPosition:
    latitude_deg: float
    longitude_deg: float
    altitude_m: float = 0.0

    def __post_init__(self) -> None:
        values = (self.latitude_deg, self.longitude_deg, self.altitude_m)
        if any(
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            for value in values
        ):
            raise ValueError("position values must be finite numbers")
        if not -90.0 <= self.latitude_deg <= 90.0:
            raise ValueError("latitude_deg must be between -90 and 90")
        if not -180.0 <= self.longitude_deg <= 180.0:
            raise ValueError("longitude_deg must be between -180 and 180")


@dataclass(frozen=True)
class GnssWaypoint:
    """A synthetic path point activated at the given fixture sequence."""

    sequence: int
    position: GnssPosition

    def __post_init__(self) -> None:
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("waypoint sequence must be a non-negative integer")
        if not isinstance(self.position, GnssPosition):
            raise ValueError("waypoint position must be GnssPosition")


@dataclass(frozen=True)
class GnssFixQualitySegment:
    """Half-open sequence interval with explicitly configured synthetic fix quality."""

    start_sequence: int
    end_sequence: int
    fix_type: FixType
    hdop: float | None
    satellites: int

    def __post_init__(self) -> None:
        if type(self.start_sequence) is not int or self.start_sequence < 0:
            raise ValueError("start_sequence must be a non-negative integer")
        if type(self.end_sequence) is not int or self.end_sequence <= self.start_sequence:
            raise ValueError("end_sequence must be greater than start_sequence")
        if not isinstance(self.fix_type, FixType):
            raise ValueError("fix_type must be FixType")
        if type(self.satellites) is not int or not 0 <= self.satellites <= 64:
            raise ValueError("satellites must be between 0 and 64")
        if self.fix_type is FixType.NO_FIX:
            if self.hdop is not None or self.satellites != 0:
                raise ValueError("no-fix segments require hdop=None and zero satellites")
        else:
            if (
                isinstance(self.hdop, bool)
                or not isinstance(self.hdop, (int, float))
                or not math.isfinite(self.hdop)
                or self.hdop <= 0
            ):
                raise ValueError("a valid fix requires finite positive HDOP")
            minimum = 3 if self.fix_type is FixType.TWO_D else 4
            if self.satellites < minimum:
                raise ValueError(
                    f"{self.fix_type.value} fix requires at least {minimum} satellites"
                )


@dataclass(frozen=True)
class GnssFaultInjection:
    sequence: int
    status: InputStatus

    def __post_init__(self) -> None:
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("fault sequence must be a non-negative integer")
        if not isinstance(self.status, InputStatus) or self.status not in _FAULT_STATUSES:
            raise ValueError("fault status must be an explicit non-valid InputStatus")


@dataclass(frozen=True)
class GnssSimulationConfig:
    seed: int
    frame_count: int
    timestamp_step_us: int
    waypoints: tuple[GnssWaypoint, ...]
    quality_segments: tuple[GnssFixQualitySegment, ...] = ()
    faults: tuple[GnssFaultInjection, ...] = ()
    max_position_error_m: float = 20.0
    user_equivalent_range_error_m: float = 2.5
    configuration_id: int = 0

    def __post_init__(self) -> None:
        if type(self.seed) is not int or not 0 <= self.seed <= _MASK64:
            raise ValueError("seed must be an unsigned 64-bit integer")
        if type(self.frame_count) is not int or not 1 <= self.frame_count <= _MAX_FRAMES:
            raise ValueError(f"frame_count must be between 1 and {_MAX_FRAMES}")
        if type(self.timestamp_step_us) is not int or self.timestamp_step_us <= 0:
            raise ValueError("timestamp_step_us must be a positive fixture-clock step")
        if (self.frame_count - 1) * self.timestamp_step_us > _MASK64:
            raise ValueError("fixture timestamps exceed unsigned 64-bit range")
        if type(self.configuration_id) is not int or not 0 <= self.configuration_id <= 0xFFFFFFFF:
            raise ValueError("configuration_id must be unsigned 32-bit")
        for name, value, maximum in (
            ("max_position_error_m", self.max_position_error_m, 10_000.0),
            ("user_equivalent_range_error_m", self.user_equivalent_range_error_m, 1_000.0),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or not 0 < value <= maximum
            ):
                raise ValueError(f"{name} must be finite, positive, and at most {maximum}")

        if not isinstance(self.waypoints, tuple) or not self.waypoints:
            raise ValueError("waypoints must be a non-empty tuple")
        if any(not isinstance(point, GnssWaypoint) for point in self.waypoints):
            raise ValueError("waypoints must contain GnssWaypoint values")
        sequences = [point.sequence for point in self.waypoints]
        if sequences[0] != 0 or sequences != sorted(set(sequences)):
            raise ValueError("waypoints must start at sequence zero and be strictly increasing")
        if sequences[-1] >= self.frame_count:
            raise ValueError("waypoint sequence must be inside the configured replay")

        segments = self.quality_segments
        if not segments:
            segments = (
                GnssFixQualitySegment(0, self.frame_count, FixType.THREE_D, 1.0, 8),
            )
            object.__setattr__(self, "quality_segments", segments)
        if not isinstance(segments, tuple) or any(
            not isinstance(item, GnssFixQualitySegment) for item in segments
        ):
            raise ValueError("quality_segments must contain GnssFixQualitySegment values")
        expected_start = 0
        for segment in segments:
            if (
                segment.start_sequence != expected_start
                or segment.end_sequence > self.frame_count
            ):
                raise ValueError("quality segments must be contiguous and within frame_count")
            expected_start = segment.end_sequence
        if expected_start != self.frame_count:
            raise ValueError("quality segments must cover every configured sequence")

        if not isinstance(self.faults, tuple) or any(
            not isinstance(item, GnssFaultInjection) for item in self.faults
        ):
            raise ValueError("faults must contain GnssFaultInjection values")
        fault_sequences = [fault.sequence for fault in self.faults]
        if len(fault_sequences) != len(set(fault_sequences)):
            raise ValueError("fault sequences must be unique")
        if any(sequence >= self.frame_count for sequence in fault_sequences):
            raise ValueError("fault sequence is outside frame_count")


@dataclass(frozen=True)
class GnssGroundTruth:
    sequence: int
    timestamp_us: int
    position: GnssPosition


@dataclass(frozen=True)
class GnssFix:
    sequence: int
    timestamp_us: int
    position: GnssPosition
    fix_type: FixType
    hdop: float
    satellites: int
    accuracy_m: float
    source: str
    evidence_class: str
    configuration_id: int


@dataclass(frozen=True)
class GnssFrame:
    sequence: int
    timestamp_us: int
    status: InputStatus
    fix_type: FixType
    hdop: float | None
    satellites: int
    ground_truth: GnssGroundTruth
    fix: GnssFix | None


@dataclass(frozen=True)
class GnssSimulation:
    seed: int
    timestamp_step_us: int
    configuration_id: int
    frames: tuple[GnssFrame, ...]
    source: str = "SIMULATED"
    evidence_class: str = "synthetic"


class _XorShift64Star:
    """Fixed-algorithm PRNG, independent of Python random module versions."""

    def __init__(self, seed: int) -> None:
        self._state = seed if seed != 0 else _NONZERO_SEED

    def next_u64(self) -> int:
        value = self._state
        value ^= value >> 12
        value ^= (value << 25) & _MASK64
        value ^= value >> 27
        self._state = value & _MASK64
        return (self._state * _MULTIPLIER) & _MASK64

    def unit_interval(self) -> float:
        return self.next_u64() / (_MASK64 + 1)


def _interpolate_path(
    waypoints: tuple[GnssWaypoint, ...], sequence: int
) -> GnssPosition:
    for index in range(len(waypoints) - 1):
        left, right = waypoints[index], waypoints[index + 1]
        if sequence <= right.sequence:
            fraction = (sequence - left.sequence) / (right.sequence - left.sequence)
            return GnssPosition(
                latitude_deg=(
                    left.position.latitude_deg
                    + (right.position.latitude_deg - left.position.latitude_deg) * fraction
                ),
                longitude_deg=(
                    left.position.longitude_deg
                    + (right.position.longitude_deg - left.position.longitude_deg) * fraction
                ),
                altitude_m=(
                    left.position.altitude_m
                    + (right.position.altitude_m - left.position.altitude_m) * fraction
                ),
            )
    return waypoints[-1].position


def _quality_at(
    segments: tuple[GnssFixQualitySegment, ...], sequence: int
) -> GnssFixQualitySegment:
    for segment in segments:
        if segment.start_sequence <= sequence < segment.end_sequence:
            return segment
    raise ValueError("no fix-quality segment covers the requested sequence")


def _offset_position(
    position: GnssPosition, distance_m: float, bearing_rad: float
) -> GnssPosition:
    north_m = distance_m * math.cos(bearing_rad)
    east_m = distance_m * math.sin(bearing_rad)
    latitude = position.latitude_deg + math.degrees(north_m / _EARTH_RADIUS_M)
    cosine = max(abs(math.cos(math.radians(position.latitude_deg))), 1e-6)
    longitude = position.longitude_deg + math.degrees(
        east_m / (_EARTH_RADIUS_M * cosine)
    )
    longitude = ((longitude + 180.0) % 360.0) - 180.0
    return GnssPosition(
        latitude_deg=max(-90.0, min(90.0, latitude)),
        longitude_deg=longitude,
        altitude_m=position.altitude_m,
    )


def generate_gnss(config: GnssSimulationConfig) -> GnssSimulation:
    """Generate a deterministic path, quality state, bounded error, and provenance."""

    if not isinstance(config, GnssSimulationConfig):
        raise ValueError("config must be GnssSimulationConfig")
    generator = _XorShift64Star(config.seed)
    fault_map = {fault.sequence: fault.status for fault in config.faults}
    frames: list[GnssFrame] = []

    for sequence in range(config.frame_count):
        timestamp_us = sequence * config.timestamp_step_us
        truth_position = _interpolate_path(config.waypoints, sequence)
        truth = GnssGroundTruth(sequence, timestamp_us, truth_position)
        quality = _quality_at(config.quality_segments, sequence)
        status = fault_map.get(sequence, InputStatus.VALID)

        # Consume error samples for every frame so injected outages do not shift
        # the later deterministic path of synthetic receiver noise.
        distance_random = generator.unit_interval()
        bearing_random = generator.unit_interval()

        if quality.fix_type is FixType.NO_FIX and status is InputStatus.VALID:
            status = InputStatus.MISSING

        fix: GnssFix | None = None
        if status is InputStatus.VALID and quality.fix_type is not FixType.NO_FIX:
            assert quality.hdop is not None
            accuracy_m = min(
                config.max_position_error_m,
                float(quality.hdop) * config.user_equivalent_range_error_m,
            )
            distance = math.sqrt(distance_random) * accuracy_m
            bearing = 2.0 * math.pi * bearing_random
            reported = _offset_position(truth_position, distance, bearing)
            fix = GnssFix(
                sequence=sequence,
                timestamp_us=timestamp_us,
                position=reported,
                fix_type=quality.fix_type,
                hdop=float(quality.hdop),
                satellites=quality.satellites,
                accuracy_m=accuracy_m,
                source="SIMULATED",
                evidence_class="synthetic",
                configuration_id=config.configuration_id,
            )

        frames.append(
            GnssFrame(
                sequence=sequence,
                timestamp_us=timestamp_us,
                status=status,
                fix_type=quality.fix_type,
                hdop=quality.hdop,
                satellites=quality.satellites,
                ground_truth=truth,
                fix=fix,
            )
        )

    return GnssSimulation(
        seed=config.seed,
        timestamp_step_us=config.timestamp_step_us,
        configuration_id=config.configuration_id,
        frames=tuple(frames),
    )


def serialize_json(frame: GnssFrame) -> str:
    """Serialize only the reported fix; latent synthetic truth is never exported."""

    if not isinstance(frame, GnssFrame):
        raise ValueError("frame must be GnssFrame")
    fix = frame.fix
    payload = {
        "sequence": frame.sequence,
        "timestamp_us": frame.timestamp_us,
        "status": frame.status.value,
        "fix_type": frame.fix_type.value,
        "hdop": frame.hdop,
        "satellites": frame.satellites,
        "source": "SIMULATED",
        "evidence_class": "synthetic",
        "configuration_id": fix.configuration_id if fix is not None else None,
        "position": None if fix is None else {
            "latitude_deg": fix.position.latitude_deg,
            "longitude_deg": fix.position.longitude_deg,
            "altitude_m": fix.position.altitude_m,
        },
        "accuracy_m": None if fix is None else fix.accuracy_m,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


def serialize_nmea_like(frame: GnssFrame) -> str:
    """Emit one checksummed proprietary NMEA-like sentence with provenance."""

    if not isinstance(frame, GnssFrame):
        raise ValueError("frame must be GnssFrame")
    fix = frame.fix
    fields = [
        "PHGNSS",
        str(frame.timestamp_us),
        str(frame.sequence),
        frame.status.value,
        frame.fix_type.value,
        "" if frame.hdop is None else f"{frame.hdop:.2f}",
        str(frame.satellites),
        "" if fix is None else f"{fix.position.latitude_deg:.7f}",
        "" if fix is None else f"{fix.position.longitude_deg:.7f}",
        "" if fix is None else f"{fix.position.altitude_m:.2f}",
        "" if fix is None else f"{fix.accuracy_m:.3f}",
        "SIMULATED",
    ]
    payload = ",".join(fields)
    checksum = 0
    for character in payload:
        checksum ^= ord(character)
    return "$" + payload + "*" + f"{checksum:02X}"
