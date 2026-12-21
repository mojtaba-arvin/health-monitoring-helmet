"""Deterministic six-axis IMU motion fixtures on the existing raw HAL sample type."""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

from sim.physiology.imu import (
    DEFAULT_MOTION_PROFILES,
    FallPhase,
    FallTrajectoryConfig,
    MotionProfile,
    MotionState,
    MotionStateSegment,
    fall_phase_at,
)
from sim.signals.model import ChannelRead, ImuSample, InputStatus, SampleMetadata

_I16_MIN = -0x8000
_I16_MAX = 0x7FFF
_U32_MAX = 0xFFFFFFFF
_U64_MAX = 0xFFFFFFFFFFFFFFFF
_UNAVAILABLE_STATUSES = {
    InputStatus.FAULT,
    InputStatus.MISSING,
    InputStatus.TRANSPORT_FAULT,
    InputStatus.DEVICE_FAULT,
}


@dataclass(frozen=True)
class ImuFaultInjection:
    sequence: int
    status: InputStatus

    def __post_init__(self) -> None:
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("fault sequence must be non-negative")
        if not isinstance(self.status, InputStatus) or self.status in {
            InputStatus.VALID,
            InputStatus.SATURATED,
        }:
            raise ValueError("fault status must be non-valid and non-saturation")


@dataclass(frozen=True)
class ImuMotionConfig:
    seed: int
    frame_count: int
    timestamp_step_us: int
    motion_state: MotionState = MotionState.STANDING
    state_segments: tuple[MotionStateSegment, ...] = ()
    scenario_version: int = 1
    configuration_id: int = 1
    profiles: tuple[MotionProfile, ...] = DEFAULT_MOTION_PROFILES
    acceleration_bias_counts: tuple[int, int, int] = (0, 0, 0)
    angular_rate_bias_counts: tuple[int, int, int] = (0, 0, 0)
    acceleration_drift_counts_per_frame: tuple[int, int, int] = (0, 0, 0)
    angular_rate_drift_counts_per_frame: tuple[int, int, int] = (0, 0, 0)
    acceleration_noise_stddev_counts: float = 0.0
    angular_rate_noise_stddev_counts: float = 0.0
    saturation_sequences: tuple[int, ...] = ()
    faults: tuple[ImuFaultInjection, ...] = ()
    fall_trajectory: FallTrajectoryConfig | None = None

    def __post_init__(self) -> None:
        if type(self.seed) is not int or not 0 <= self.seed <= _U64_MAX:
            raise ValueError("seed must be an unsigned 64-bit integer")
        if type(self.frame_count) is not int or not 1 <= self.frame_count <= 4096:
            raise ValueError("frame_count must be between 1 and 4096")
        if type(self.timestamp_step_us) is not int or self.timestamp_step_us <= 0:
            raise ValueError("timestamp_step_us must be a positive integer")
        if (self.frame_count - 1) * self.timestamp_step_us > _U64_MAX:
            raise ValueError("fixture timestamps exceed unsigned 64-bit range")
        if not isinstance(self.motion_state, MotionState):
            raise ValueError("motion_state must be MotionState")
        if type(self.scenario_version) is not int or self.scenario_version < 1:
            raise ValueError("scenario_version must be positive")
        if type(self.configuration_id) is not int or not 0 <= self.configuration_id <= _U32_MAX:
            raise ValueError("configuration_id must be unsigned 32-bit")
        for name, values in (
            ("acceleration_bias_counts", self.acceleration_bias_counts),
            ("angular_rate_bias_counts", self.angular_rate_bias_counts),
            ("acceleration_drift_counts_per_frame", self.acceleration_drift_counts_per_frame),
            ("angular_rate_drift_counts_per_frame", self.angular_rate_drift_counts_per_frame),
        ):
            if not isinstance(values, tuple) or len(values) != 3 or any(
                type(value) is not int or not -_I16_MAX <= value <= _I16_MAX for value in values
            ):
                raise ValueError(f"{name} must be a three-axis signed-count tuple")
        for name, value in (
            ("acceleration_noise_stddev_counts", self.acceleration_noise_stddev_counts),
            ("angular_rate_noise_stddev_counts", self.angular_rate_noise_stddev_counts),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or not 0 <= value <= 2000
            ):
                raise ValueError(f"{name} must be between zero and 2000")

        if not isinstance(self.profiles, tuple) or any(
            not isinstance(profile, MotionProfile) for profile in self.profiles
        ):
            raise ValueError("profiles must contain MotionProfile values")
        profile_states = [profile.state for profile in self.profiles]
        if set(profile_states) != set(state for state in MotionState if state is not MotionState.FALL):
            raise ValueError("exactly one profile is required for every non-fall motion state")
        if len(profile_states) != len(set(profile_states)):
            raise ValueError("motion profiles must not duplicate a state")
        sample_rate_hz = 1_000_000 / self.timestamp_step_us
        if any(profile.frequency_hz >= sample_rate_hz / 2 for profile in self.profiles):
            raise ValueError("motion profile frequencies must remain below the fixture Nyquist rate")

        segments = self.state_segments or (MotionStateSegment(0, self.frame_count, self.motion_state),)
        if not isinstance(self.state_segments, tuple) or any(
            not isinstance(segment, MotionStateSegment) for segment in self.state_segments
        ):
            raise ValueError("state_segments must contain MotionStateSegment values")
        if segments[0].start_sequence != 0 or segments[-1].end_sequence != self.frame_count:
            raise ValueError("state segments must cover the complete replay")
        for previous, current in zip(segments, segments[1:]):
            if previous.end_sequence != current.start_sequence:
                raise ValueError("state segments must be contiguous and non-overlapping")
        if any(segment.end_sequence > self.frame_count for segment in segments):
            raise ValueError("state segment exceeds frame_count")
        fall_segments = [segment for segment in segments if segment.state is MotionState.FALL]
        if bool(fall_segments) != (self.fall_trajectory is not None):
            raise ValueError("a fall trajectory is required exactly when a FALL segment is declared")
        if len(fall_segments) > 1:
            raise ValueError("one explicit fall-event sequence is supported per replay")
        if fall_segments:
            fall = self.fall_trajectory
            segment = fall_segments[0]
            if (
                fall.freefall_start_sequence < segment.start_sequence
                or fall.impact_end_sequence > segment.end_sequence
                or (
                    fall.weak_motion_enabled
                    and fall.weak_motion_end_sequence > segment.end_sequence
                )
            ):
                raise ValueError("fall phases must remain inside the FALL state segment")
        elif self.fall_trajectory is not None:
            raise ValueError("fall_trajectory cannot be supplied without a FALL segment")

        if not isinstance(self.saturation_sequences, tuple):
            raise ValueError("saturation_sequences must be a tuple")
        if any(type(seq) is not int or not 0 <= seq < self.frame_count for seq in self.saturation_sequences):
            raise ValueError("saturation sequence is outside the replay")
        if len(set(self.saturation_sequences)) != len(self.saturation_sequences):
            raise ValueError("saturation sequences must be unique")
        if not isinstance(self.faults, tuple) or any(
            not isinstance(fault, ImuFaultInjection) for fault in self.faults
        ):
            raise ValueError("faults must contain ImuFaultInjection values")
        fault_sequences = [fault.sequence for fault in self.faults]
        if any(sequence >= self.frame_count for sequence in fault_sequences):
            raise ValueError("fault sequence is outside the replay")
        if len(set(fault_sequences)) != len(fault_sequences):
            raise ValueError("fault sequences must be unique")
        if set(fault_sequences).intersection(self.saturation_sequences):
            raise ValueError("a sequence cannot have both saturation and fault injection")

        noise_bound = math.ceil(6 * max(
            self.acceleration_noise_stddev_counts,
            self.angular_rate_noise_stddev_counts,
        ))
        for axis in range(3):
            drift_bound = max(
                abs(self.acceleration_drift_counts_per_frame[axis]),
                abs(self.angular_rate_drift_counts_per_frame[axis]),
            ) * (self.frame_count - 1)
            bias_bound = max(
                abs(self.acceleration_bias_counts[axis]),
                abs(self.angular_rate_bias_counts[axis]),
            )
            for profile in self.profiles:
                bound = max(
                    abs(profile.acceleration_baseline_counts[axis]) + profile.acceleration_amplitude_counts[axis],
                    abs(profile.angular_rate_baseline_counts[axis]) + profile.angular_rate_amplitude_counts[axis],
                ) + bias_bound + drift_bound + noise_bound
                if bound > _I16_MAX:
                    raise ValueError("configured motion profile can exceed signed 16-bit sample range")
        if self.fall_trajectory is not None:
            fall = self.fall_trajectory
            if fall.weak_motion_frequency_hz >= sample_rate_hz / 2:
                raise ValueError("weak-motion frequency must remain below the fixture Nyquist rate")
            for axis in range(3):
                drift_bound = max(
                    abs(self.acceleration_drift_counts_per_frame[axis]),
                    abs(self.angular_rate_drift_counts_per_frame[axis]),
                ) * (self.frame_count - 1)
                bias_bound = max(
                    abs(self.acceleration_bias_counts[axis]),
                    abs(self.angular_rate_bias_counts[axis]),
                )
                bound = max(
                    abs(fall.rest_acceleration_counts[axis]),
                    abs(fall.rest_angular_rate_counts[axis]),
                    abs(fall.impact_acceleration_counts[axis]),
                    abs(fall.impact_angular_rate_counts[axis]),
                    abs(fall.rest_acceleration_counts[axis]) + fall.weak_motion_acceleration_amplitude_counts[axis],
                    abs(fall.rest_angular_rate_counts[axis]) + fall.weak_motion_angular_rate_amplitude_counts[axis],
                ) + bias_bound + drift_bound + noise_bound
                if bound > _I16_MAX:
                    raise ValueError("configured fall trajectory can exceed signed 16-bit sample range")


@dataclass(frozen=True)
class ImuScenarioTruth:
    sequence: int
    timestamp_us: int
    seed: int
    scenario_version: int
    motion_state: MotionState
    fall_phase: FallPhase | None


@dataclass(frozen=True)
class ImuMotionFrame:
    estimator_input: ChannelRead[ImuSample]
    ground_truth: ImuScenarioTruth


@dataclass(frozen=True)
class ImuMotionResult:
    seed: int
    scenario_version: int
    timestamp_step_us: int
    frames: tuple[ImuMotionFrame, ...]
    evidence_scope: str = "SOFTWARE_SIMULATION_ONLY"

    def __post_init__(self) -> None:
        if self.evidence_scope != "SOFTWARE_SIMULATION_ONLY":
            raise ValueError("synthetic IMU output cannot be promoted to physical HIL or safety evidence")
        if not isinstance(self.frames, tuple) or any(
            not isinstance(frame, ImuMotionFrame) for frame in self.frames
        ):
            raise ValueError("frames must be a tuple of ImuMotionFrame values")

    @property
    def estimator_inputs(self) -> tuple[ChannelRead[ImuSample], ...]:
        return tuple(frame.estimator_input for frame in self.frames)


class _XorShift64Star:
    def __init__(self, seed: int) -> None:
        self.state = seed if seed else 0x9E3779B97F4A7C15

    def uniform(self) -> float:
        value = self.state
        value ^= value >> 12
        value ^= (value << 25) & _U64_MAX
        value ^= value >> 27
        self.state = value & _U64_MAX
        output = (self.state * 0x2545F4914F6CDD1D) & _U64_MAX
        return (output >> 11) / float(1 << 53)

    def normal(self) -> float:
        first = max(self.uniform(), 1.0 / float(1 << 53))
        second = self.uniform()
        return math.sqrt(-2.0 * math.log(first)) * math.cos(2.0 * math.pi * second)


def _state_for_sequence(config: ImuMotionConfig, sequence: int) -> MotionState:
    if not config.state_segments:
        return config.motion_state
    for segment in config.state_segments:
        if segment.start_sequence <= sequence < segment.end_sequence:
            return segment.state
    raise ValueError("sequence is not covered by state segments")


def _fall_components(
    fall: FallTrajectoryConfig,
    phase: FallPhase,
    time_seconds: float,
    axis: int,
) -> tuple[float, float, float, float, float]:
    if phase is FallPhase.FREEFALL:
        return (
            fall.rest_acceleration_counts[axis] * fall.freefall_gain,
            fall.rest_angular_rate_counts[axis] * fall.freefall_gain,
            0.0, 0.0, fall.weak_motion_frequency_hz,
        )
    if phase is FallPhase.IMPACT:
        return (
            float(fall.impact_acceleration_counts[axis]),
            float(fall.impact_angular_rate_counts[axis]),
            0.0, 0.0, fall.weak_motion_frequency_hz,
        )
    if phase is FallPhase.WEAK_MOTION:
        angle = 2.0 * math.pi * fall.weak_motion_frequency_hz * time_seconds + axis * 2.0 * math.pi / 3.0
        return (
            float(fall.rest_acceleration_counts[axis]),
            float(fall.rest_angular_rate_counts[axis]),
            fall.weak_motion_acceleration_amplitude_counts[axis] * math.sin(angle),
            fall.weak_motion_angular_rate_amplitude_counts[axis] * math.cos(angle),
            fall.weak_motion_frequency_hz,
        )
    return (
        float(fall.rest_acceleration_counts[axis]),
        float(fall.rest_angular_rate_counts[axis]),
        0.0, 0.0, fall.weak_motion_frequency_hz,
    )


def _read(sample: ImuSample, status: InputStatus) -> ChannelRead[ImuSample]:
    if status in _UNAVAILABLE_STATUSES:
        return ChannelRead(sample=None, unavailable_status=status)
    return ChannelRead(sample=sample)


def generate_imu_motion(config: ImuMotionConfig) -> ImuMotionResult:
    """Generate raw six-axis samples and separate scenario ground-truth labels."""
    if not isinstance(config, ImuMotionConfig):
        raise ValueError("config must be ImuMotionConfig")
    profiles = {profile.state: profile for profile in config.profiles}
    faults = {fault.sequence: fault.status for fault in config.faults}
    saturated_sequences = set(config.saturation_sequences)
    generator = _XorShift64Star(config.seed)
    frames: list[ImuMotionFrame] = []

    for sequence in range(config.frame_count):
        timestamp_us = sequence * config.timestamp_step_us
        time_seconds = timestamp_us / 1_000_000.0
        state = _state_for_sequence(config, sequence)
        fall_phase = fall_phase_at(config.fall_trajectory, sequence) if state is MotionState.FALL else None
        acceleration: list[int] = []
        angular_rate: list[int] = []
        overflow = False
        for axis in range(3):
            acceleration_noise = generator.normal() * config.acceleration_noise_stddev_counts
            angular_noise = generator.normal() * config.angular_rate_noise_stddev_counts
            if state is MotionState.FALL:
                fall = config.fall_trajectory
                acc_base, gyro_base, acc_motion, gyro_motion, frequency = _fall_components(
                    fall, fall_phase, time_seconds, axis
                )
                angle = 2.0 * math.pi * frequency * time_seconds + axis * 2.0 * math.pi / 3.0
                acc_wave = acc_motion
                gyro_wave = gyro_motion
                if fall_phase is FallPhase.FREEFALL:
                    acc_wave = 0.0
                    gyro_wave = 0.0
            else:
                profile = profiles[state]
                angle = 2.0 * math.pi * profile.frequency_hz * time_seconds + axis * 2.0 * math.pi / 3.0
                acc_base = profile.acceleration_baseline_counts[axis]
                gyro_base = profile.angular_rate_baseline_counts[axis]
                acc_wave = profile.acceleration_amplitude_counts[axis] * math.sin(angle)
                gyro_wave = profile.angular_rate_amplitude_counts[axis] * math.cos(angle)

            acc_value = (
                acc_base + acc_wave + config.acceleration_bias_counts[axis]
                + config.acceleration_drift_counts_per_frame[axis] * sequence + acceleration_noise
            )
            gyro_value = (
                gyro_base + gyro_wave + config.angular_rate_bias_counts[axis]
                + config.angular_rate_drift_counts_per_frame[axis] * sequence + angular_noise
            )
            acc_rounded, gyro_rounded = int(round(acc_value)), int(round(gyro_value))
            if not _I16_MIN <= acc_rounded <= _I16_MAX or not _I16_MIN <= gyro_rounded <= _I16_MAX:
                overflow = True
            acceleration.append(max(_I16_MIN, min(_I16_MAX, acc_rounded)))
            angular_rate.append(max(_I16_MIN, min(_I16_MAX, gyro_rounded)))

        status = faults.get(sequence, InputStatus.VALID)
        if sequence in saturated_sequences or overflow:
            status = InputStatus.SATURATED
            acceleration = [_I16_MAX, _I16_MAX, _I16_MAX]
            angular_rate = [_I16_MAX, _I16_MAX, _I16_MAX]
        sample = ImuSample(
            metadata=SampleMetadata(timestamp_us, sequence, status),
            acceleration_counts=tuple(acceleration),
            angular_rate_counts=tuple(angular_rate),
            configuration_id=config.configuration_id,
        )
        frames.append(
            ImuMotionFrame(
                estimator_input=_read(sample, status),
                ground_truth=ImuScenarioTruth(
                    sequence=sequence,
                    timestamp_us=timestamp_us,
                    seed=config.seed,
                    scenario_version=config.scenario_version,
                    motion_state=state,
                    fall_phase=fall_phase,
                ),
            )
        )
    return ImuMotionResult(
        seed=config.seed,
        scenario_version=config.scenario_version,
        timestamp_step_us=config.timestamp_step_us,
        frames=tuple(frames),
    )
