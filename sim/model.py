"""Deterministic opaque raw-count fixtures and channel fault injection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

_MASK64 = 0xFFFFFFFFFFFFFFFF
_NONZERO_SEED = 0x9E3779B97F4A7C15
_MULTIPLIER = 0x2545F4914F6CDD1D
_CHANNELS = {"optical", "imu"}
_FAULT_STATUSES = {
    "fault",
    "missing",
    "stale",
    "saturated",
    "invalid",
    "transport_fault",
    "device_fault",
    "fifo_overrun",
}


@dataclass(frozen=True)
class FaultInjection:
    """Apply one explicit non-valid status to a channel/sequence pair."""

    channel: str
    sequence: int
    status: str

    def __post_init__(self) -> None:
        if self.channel not in _CHANNELS:
            raise ValueError(f"unknown simulator channel: {self.channel}")
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("fault sequence must be a non-negative integer")
        if self.status not in _FAULT_STATUSES:
            raise ValueError(f"unsupported fault status: {self.status}")


@dataclass(frozen=True)
class SimulationConfig:
    """Explicit fixture parameters; timestamp step is not a sensor rate."""

    seed: int
    frame_count: int
    timestamp_step_us: int
    faults: tuple[FaultInjection, ...] = ()
    configuration_id: int = 0

    def __post_init__(self) -> None:
        if type(self.seed) is not int or not 0 <= self.seed <= _MASK64:
            raise ValueError("seed must be an unsigned 64-bit integer")
        if type(self.frame_count) is not int or self.frame_count <= 0:
            raise ValueError("frame_count must be a positive integer")
        if type(self.timestamp_step_us) is not int or self.timestamp_step_us <= 0:
            raise ValueError("timestamp_step_us must be an explicit positive integer")
        if (self.frame_count - 1) * self.timestamp_step_us > _MASK64:
            raise ValueError("fixture timestamps exceed the core's unsigned 64-bit range")
        if (
            type(self.configuration_id) is not int
            or not 0 <= self.configuration_id <= 0xFFFFFFFF
        ):
            raise ValueError("configuration_id must be an unsigned 32-bit integer")

        seen: set[tuple[str, int]] = set()
        for fault in self.faults:
            if not isinstance(fault, FaultInjection):
                raise ValueError("faults must contain FaultInjection values")
            if fault.sequence >= self.frame_count:
                raise ValueError("fault sequence is outside the configured replay")
            key = (fault.channel, fault.sequence)
            if key in seen:
                raise ValueError(f"duplicate fault injection for {key}")
            seen.add(key)


@dataclass(frozen=True)
class RawObservation:
    """Opaque synthetic raw counts with explicit status and provenance."""

    channel: str
    timestamp_us: int
    sequence: int
    status: str
    raw_counts: Optional[tuple[int, ...]]
    configuration_id: int


@dataclass(frozen=True)
class SimulationFrame:
    """One deterministic timestamp containing independent channel outputs."""

    timestamp_us: int
    optical: RawObservation
    imu: RawObservation


class _XorShift64Star:
    """Small fixed-algorithm PRNG, independent of Python random module versions."""

    def __init__(self, seed: int) -> None:
        self._state = seed if seed != 0 else _NONZERO_SEED

    def next_u64(self) -> int:
        value = self._state
        value ^= value >> 12
        value ^= (value << 25) & _MASK64
        value ^= value >> 27
        self._state = value & _MASK64
        return (self._state * _MULTIPLIER) & _MASK64

    def next_u32(self) -> int:
        return self.next_u64() & 0xFFFFFFFF

    def next_i16(self) -> int:
        value = self.next_u64() & 0xFFFF
        return value - 0x10000 if value >= 0x8000 else value


def simulate(config: SimulationConfig) -> tuple[SimulationFrame, ...]:
    """Generate repeatable opaque PPG/IMU count fixtures and injected faults.

    The generator consumes the same PRNG values regardless of fault injection.
    A missing observation has no raw counts; stale/invalid/faulted observations
    retain their opaque counts but must be rejected by downstream consumers.
    """
    fault_map = {
        (fault.channel, fault.sequence): fault.status for fault in config.faults
    }
    generator = _XorShift64Star(config.seed)
    frames: list[SimulationFrame] = []

    for sequence in range(config.frame_count):
        timestamp_us = sequence * config.timestamp_step_us

        # Always consume both channels' fixture values before applying faults.
        optical_counts = (generator.next_u32(),)
        imu_counts = tuple(generator.next_i16() for _ in range(6))

        optical_status = fault_map.get(("optical", sequence), "valid")
        imu_status = fault_map.get(("imu", sequence), "valid")

        optical = RawObservation(
            channel="optical",
            timestamp_us=timestamp_us,
            sequence=sequence,
            status=optical_status,
            raw_counts=None if optical_status == "missing" else optical_counts,
            configuration_id=config.configuration_id,
        )
        imu = RawObservation(
            channel="imu",
            timestamp_us=timestamp_us,
            sequence=sequence,
            status=imu_status,
            raw_counts=None if imu_status == "missing" else imu_counts,
            configuration_id=config.configuration_id,
        )
        frames.append(
            SimulationFrame(
                timestamp_us=timestamp_us,
                optical=optical,
                imu=imu,
            )
        )

    return tuple(frames)
