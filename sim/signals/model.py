"""Deterministic raw PPG/IMU scenario fixtures for software verification.

All generated values are opaque type-domain counts. They are not calibrated,
physiological waveforms, sensor specifications, or estimates.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Generic, TypeVar

_MASK64 = 0xFFFFFFFFFFFFFFFF
_NONZERO_SEED = 0x9E3779B97F4A7C15
_MULTIPLIER = 0x2545F4914F6CDD1D
_U32_MAX = 0xFFFFFFFF
_I16_MIN = -0x8000
_I16_MAX = 0x7FFF
_MAX_FRAMES = 4096
_UNAVAILABLE_STATUSES = {
    "Fault",
    "Missing",
    "TransportFault",
    "DeviceFault",
}


class InputStatus(str, Enum):
    """Names and semantics match helmet_core::InputStatus."""

    VALID = "Valid"
    FAULT = "Fault"
    MISSING = "Missing"
    STALE = "Stale"
    SATURATED = "Saturated"
    INVALID = "Invalid"
    TRANSPORT_FAULT = "TransportFault"
    DEVICE_FAULT = "DeviceFault"
    FIFO_OVERRUN = "FifoOverrun"


class SignalScenario(str, Enum):
    """Synthetic software scenarios; none represents a physiological state."""

    BASELINE = "baseline"
    MOTION_ARTIFACT = "motion_artifact"
    BASELINE_DRIFT = "baseline_drift"


@dataclass(frozen=True)
class SampleMetadata:
    """Raw HAL metadata: fixture timestamp, per-device sequence, and status."""

    timestamp_us: int
    sequence: int
    status: InputStatus

    def __post_init__(self) -> None:
        if type(self.timestamp_us) is not int or not 0 <= self.timestamp_us <= _MASK64:
            raise ValueError("timestamp_us must be an unsigned 64-bit integer")
        if type(self.sequence) is not int or not 0 <= self.sequence <= _MASK64:
            raise ValueError("sequence must be an unsigned 64-bit integer")
        if not isinstance(self.status, InputStatus):
            raise ValueError("status must be an InputStatus value")


@dataclass(frozen=True)
class PpgSample:
    """Raw optical HAL sample; raw_count is not converted into a health metric."""

    metadata: SampleMetadata
    channel_id: int
    led_slot_id: int
    raw_count: int
    configuration_id: int

    def __post_init__(self) -> None:
        if not isinstance(self.metadata, SampleMetadata):
            raise ValueError("metadata must be SampleMetadata")
        if type(self.channel_id) is not int or not 0 <= self.channel_id <= 0xFF:
            raise ValueError("channel_id must fit in an unsigned 8-bit integer")
        if type(self.led_slot_id) is not int or not 0 <= self.led_slot_id <= 0xFF:
            raise ValueError("led_slot_id must fit in an unsigned 8-bit integer")
        if type(self.raw_count) is not int or not 0 <= self.raw_count <= _U32_MAX:
            raise ValueError("raw_count must fit in an unsigned 32-bit integer")
        if type(self.configuration_id) is not int or not 0 <= self.configuration_id <= _U32_MAX:
            raise ValueError("configuration_id must fit in an unsigned 32-bit integer")


@dataclass(frozen=True)
class ImuSample:
    """Raw six-axis HAL sample; no orientation or event classification is derived."""

    metadata: SampleMetadata
    acceleration_counts: tuple[int, int, int]
    angular_rate_counts: tuple[int, int, int]
    configuration_id: int

    def __post_init__(self) -> None:
        if not isinstance(self.metadata, SampleMetadata):
            raise ValueError("metadata must be SampleMetadata")
        for name, values in (
            ("acceleration_counts", self.acceleration_counts),
            ("angular_rate_counts", self.angular_rate_counts),
        ):
            if not isinstance(values, tuple) or len(values) != 3:
                raise ValueError(f"{name} must be a three-element tuple")
            if any(type(value) is not int or not _I16_MIN <= value <= _I16_MAX for value in values):
                raise ValueError(f"{name} values must fit in signed 16-bit integers")
        if type(self.configuration_id) is not int or not 0 <= self.configuration_id <= _U32_MAX:
            raise ValueError("configuration_id must fit in an unsigned 32-bit integer")


SampleT = TypeVar("SampleT")


@dataclass(frozen=True)
class ChannelRead(Generic[SampleT]):
    """Equivalent to HAL SampleRead: a sample or an explicit unavailable status."""

    sample: SampleT | None
    unavailable_status: InputStatus | None = None

    def __post_init__(self) -> None:
        if (self.sample is None) == (self.unavailable_status is None):
            raise ValueError("exactly one of sample or unavailable_status is required")
        if self.unavailable_status is not None:
            if not isinstance(self.unavailable_status, InputStatus):
                raise ValueError("unavailable_status must be an InputStatus value")
            if self.unavailable_status is InputStatus.VALID:
                raise ValueError("an unavailable read cannot have Valid status")


@dataclass(frozen=True)
class SignalFaultInjection:
    """Apply one explicit status to one channel and sequence."""

    channel: str
    sequence: int
    status: InputStatus

    def __post_init__(self) -> None:
        if self.channel not in {"ppg", "imu"}:
            raise ValueError("channel must be 'ppg' or 'imu'")
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("fault sequence must be a non-negative integer")
        if not isinstance(self.status, InputStatus) or self.status is InputStatus.VALID:
            raise ValueError("fault status must be a non-valid InputStatus")


@dataclass(frozen=True)
class SignalScenarioConfig:
    """Bounded fixture configuration; timestamp_step_us is not a sample rate."""

    seed: int
    frame_count: int
    timestamp_step_us: int
    scenario: SignalScenario = SignalScenario.BASELINE
    configuration_id: int = 0
    channel_id: int = 0
    led_slot_id: int = 0
    optical_baseline_counts: int = 1_000_000
    optical_noise_counts: int = 1_000
    baseline_drift_counts_per_frame: int = 5
    motion_artifact_gain: int = 10
    imu_noise_counts: int = 25
    faults: tuple[SignalFaultInjection, ...] = ()

    def __post_init__(self) -> None:
        if type(self.seed) is not int or not 0 <= self.seed <= _MASK64:
            raise ValueError("seed must be an unsigned 64-bit integer")
        if type(self.frame_count) is not int or not 1 <= self.frame_count <= _MAX_FRAMES:
            raise ValueError(f"frame_count must be between 1 and {_MAX_FRAMES}")
        if type(self.timestamp_step_us) is not int or self.timestamp_step_us <= 0:
            raise ValueError("timestamp_step_us must be an explicit positive integer")
        if (self.frame_count - 1) * self.timestamp_step_us > _MASK64:
            raise ValueError("fixture timestamps exceed the unsigned 64-bit range")
        if not isinstance(self.scenario, SignalScenario):
            raise ValueError("scenario must be a SignalScenario value")
        for name, value, maximum in (
            ("configuration_id", self.configuration_id, _U32_MAX),
            ("optical_baseline_counts", self.optical_baseline_counts, _U32_MAX),
            ("optical_noise_counts", self.optical_noise_counts, 100_000),
            ("baseline_drift_counts_per_frame", self.baseline_drift_counts_per_frame, 1_000),
            ("motion_artifact_gain", self.motion_artifact_gain, 100),
            ("imu_noise_counts", self.imu_noise_counts, 1_000),
        ):
            if type(value) is not int or not 0 <= value <= maximum:
                raise ValueError(f"{name} must be between 0 and {maximum}")
        if type(self.channel_id) is not int or not 0 <= self.channel_id <= 0xFF:
            raise ValueError("channel_id must fit in an unsigned 8-bit integer")
        if type(self.led_slot_id) is not int or not 0 <= self.led_slot_id <= 0xFF:
            raise ValueError("led_slot_id must fit in an unsigned 8-bit integer")
        drift = (
            self.baseline_drift_counts_per_frame * (self.frame_count - 1)
            if self.scenario is SignalScenario.BASELINE_DRIFT
            else 0
        )
        artifact = 400 * self.motion_artifact_gain if self.scenario is SignalScenario.MOTION_ARTIFACT else 0
        if self.optical_baseline_counts + drift + artifact + self.optical_noise_counts > _U32_MAX:
            raise ValueError("configured optical fixture can exceed the unsigned 32-bit range")
        if self.optical_baseline_counts - self.optical_noise_counts < 0:
            raise ValueError("configured optical fixture can fall below zero")
        seen: set[tuple[str, int]] = set()
        for fault in self.faults:
            if not isinstance(fault, SignalFaultInjection):
                raise ValueError("faults must contain SignalFaultInjection values")
            if fault.sequence >= self.frame_count:
                raise ValueError("fault sequence is outside the configured replay")
            key = (fault.channel, fault.sequence)
            if key in seen:
                raise ValueError(f"duplicate fault injection for {key}")
            seen.add(key)


@dataclass(frozen=True)
class ScenarioTruth:
    """Generator-owned labels, separate from every estimator or detector output."""

    scenario: SignalScenario
    scenario_version: int
    seed: int
    motion_artifact_active: bool
    baseline_drift_active: bool
    timestamp_step_us: int
    configuration_id: int
    channel_id: int
    led_slot_id: int
    optical_baseline_counts: int
    optical_noise_counts: int
    baseline_drift_counts_per_frame: int
    motion_artifact_gain: int
    imu_noise_counts: int
    faults: tuple[SignalFaultInjection, ...]


@dataclass(frozen=True)
class SignalScenarioFrame:
    timestamp_us: int
    sequence: int
    ppg: ChannelRead[PpgSample]
    imu: ChannelRead[ImuSample]
    truth: ScenarioTruth


class _XorShift64Star:
    """Fixed PRNG whose output does not depend on Python random-module versions."""

    def __init__(self, seed: int) -> None:
        self._state = seed if seed != 0 else _NONZERO_SEED

    def next_u64(self) -> int:
        value = self._state
        value ^= value >> 12
        value ^= (value << 25) & _MASK64
        value ^= value >> 27
        self._state = value & _MASK64
        return (self._state * _MULTIPLIER) & _MASK64

    def signed(self, magnitude: int) -> int:
        if magnitude == 0:
            return 0
        return int(self.next_u64() % (2 * magnitude + 1)) - magnitude


def _sample_or_unavailable(sample: SampleT, status: InputStatus) -> ChannelRead[SampleT]:
    if status.value in _UNAVAILABLE_STATUSES:
        return ChannelRead(sample=None, unavailable_status=status)
    return ChannelRead(sample=sample)


def simulate_signal_scenarios(
    config: SignalScenarioConfig,
) -> tuple[SignalScenarioFrame, ...]:
    """Generate deterministic opaque PPG/IMU samples and independent scenario truth.

    Both channels consume a fixed number of PRNG values before fault handling.
    A fault on one channel therefore cannot perturb the other channel's trace.
    """
    if not isinstance(config, SignalScenarioConfig):
        raise ValueError("config must be SignalScenarioConfig")
    generator = _XorShift64Star(config.seed)
    fault_map = {(fault.channel, fault.sequence): fault.status for fault in config.faults}
    frames: list[SignalScenarioFrame] = []

    for sequence in range(config.frame_count):
        timestamp_us = sequence * config.timestamp_step_us
        optical_noise = generator.signed(config.optical_noise_counts)
        imu_noise = tuple(generator.signed(config.imu_noise_counts) for _ in range(6))
        motion_level = ((sequence % 4) + 1) * 100 if config.scenario is SignalScenario.MOTION_ARTIFACT else 0
        drift = (
            sequence * config.baseline_drift_counts_per_frame
            if config.scenario is SignalScenario.BASELINE_DRIFT
            else 0
        )
        optical_counts = (
            config.optical_baseline_counts
            + optical_noise
            + drift
            + motion_level * config.motion_artifact_gain
        )
        acceleration = (
            motion_level + imu_noise[0],
            -motion_level + imu_noise[1],
            motion_level // 2 + imu_noise[2],
        )
        angular_rate = (
            motion_level // 2 + imu_noise[3],
            -(motion_level // 3) + imu_noise[4],
            motion_level // 4 + imu_noise[5],
        )

        ppg_status = fault_map.get(("ppg", sequence), InputStatus.VALID)
        imu_status = fault_map.get(("imu", sequence), InputStatus.VALID)
        if ppg_status is InputStatus.SATURATED:
            optical_counts = _U32_MAX
        if imu_status is InputStatus.SATURATED:
            acceleration = (_I16_MAX, _I16_MAX, _I16_MAX)
            angular_rate = (_I16_MAX, _I16_MAX, _I16_MAX)

        ppg_sample = PpgSample(
            metadata=SampleMetadata(timestamp_us, sequence, ppg_status),
            channel_id=config.channel_id,
            led_slot_id=config.led_slot_id,
            raw_count=optical_counts,
            configuration_id=config.configuration_id,
        )
        imu_sample = ImuSample(
            metadata=SampleMetadata(timestamp_us, sequence, imu_status),
            acceleration_counts=acceleration,
            angular_rate_counts=angular_rate,
            configuration_id=config.configuration_id,
        )
        frames.append(
            SignalScenarioFrame(
                timestamp_us=timestamp_us,
                sequence=sequence,
                ppg=_sample_or_unavailable(ppg_sample, ppg_status),
                imu=_sample_or_unavailable(imu_sample, imu_status),
                truth=ScenarioTruth(
                    scenario=config.scenario,
                    scenario_version=1,
                    seed=config.seed,
                    motion_artifact_active=config.scenario is SignalScenario.MOTION_ARTIFACT,
                    baseline_drift_active=config.scenario is SignalScenario.BASELINE_DRIFT,
                    timestamp_step_us=config.timestamp_step_us,
                    configuration_id=config.configuration_id,
                    channel_id=config.channel_id,
                    led_slot_id=config.led_slot_id,
                    optical_baseline_counts=config.optical_baseline_counts,
                    optical_noise_counts=config.optical_noise_counts,
                    baseline_drift_counts_per_frame=config.baseline_drift_counts_per_frame,
                    motion_artifact_gain=config.motion_artifact_gain,
                    imu_noise_counts=config.imu_noise_counts,
                    faults=config.faults,
                ),
            )
        )
    return tuple(frames)
