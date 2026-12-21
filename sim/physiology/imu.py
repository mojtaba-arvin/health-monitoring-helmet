"""Versioned synthetic IMU motion profiles and fall-event phase parameters.

All vectors are raw count fixtures. They are not calibrated units, safety
thresholds, fall-detector outputs, or evidence of physical sensor behavior.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class MotionState(str, Enum):
    STANDING = "standing"
    WALKING = "walking"
    RUNNING = "running"
    SITTING = "sitting"
    LYING = "lying"
    FALL = "fall"


class FallPhase(str, Enum):
    PRE_EVENT = "pre_event"
    FREEFALL = "freefall_like"
    IMPACT = "impact_like"
    STILLNESS = "post_event_stillness"
    WEAK_MOTION = "optional_weak_motion"


_NON_FALL_STATES = (
    MotionState.STANDING,
    MotionState.WALKING,
    MotionState.RUNNING,
    MotionState.SITTING,
    MotionState.LYING,
)


def _vector(name: str, values: tuple[int, int, int], *, nonnegative: bool = False) -> None:
    if not isinstance(values, tuple) or len(values) != 3:
        raise ValueError(f"{name} must be a three-element tuple")
    lower = 0 if nonnegative else -32768
    if any(type(value) is not int or not lower <= value <= 32767 for value in values):
        raise ValueError(f"{name} values must fit the configured signed-count range")


@dataclass(frozen=True)
class MotionProfile:
    state: MotionState
    acceleration_baseline_counts: tuple[int, int, int]
    angular_rate_baseline_counts: tuple[int, int, int]
    acceleration_amplitude_counts: tuple[int, int, int]
    angular_rate_amplitude_counts: tuple[int, int, int]
    frequency_hz: float

    def __post_init__(self) -> None:
        if self.state not in _NON_FALL_STATES:
            raise ValueError("motion profile state must be a non-fall motion state")
        _vector("acceleration_baseline_counts", self.acceleration_baseline_counts)
        _vector("angular_rate_baseline_counts", self.angular_rate_baseline_counts)
        _vector("acceleration_amplitude_counts", self.acceleration_amplitude_counts, nonnegative=True)
        _vector("angular_rate_amplitude_counts", self.angular_rate_amplitude_counts, nonnegative=True)
        if (
            isinstance(self.frequency_hz, bool)
            or not isinstance(self.frequency_hz, (int, float))
            or not math.isfinite(self.frequency_hz)
            or self.frequency_hz <= 0
        ):
            raise ValueError("motion profile frequency must be finite and positive")


@dataclass(frozen=True)
class MotionStateSegment:
    start_sequence: int
    end_sequence: int
    state: MotionState

    def __post_init__(self) -> None:
        if type(self.start_sequence) is not int or self.start_sequence < 0:
            raise ValueError("segment start must be a non-negative sequence")
        if type(self.end_sequence) is not int or self.end_sequence <= self.start_sequence:
            raise ValueError("segment end must be greater than its start")
        if not isinstance(self.state, MotionState):
            raise ValueError("segment state must be MotionState")


@dataclass(frozen=True)
class FallTrajectoryConfig:
    freefall_start_sequence: int
    freefall_end_sequence: int
    impact_end_sequence: int
    weak_motion_enabled: bool = False
    weak_motion_start_sequence: int = 0
    weak_motion_end_sequence: int = 0
    freefall_gain: float = 0.05
    rest_acceleration_counts: tuple[int, int, int] = (0, 0, 16000)
    rest_angular_rate_counts: tuple[int, int, int] = (0, 0, 0)
    impact_acceleration_counts: tuple[int, int, int] = (0, 0, 24000)
    impact_angular_rate_counts: tuple[int, int, int] = (0, 0, 12000)
    weak_motion_acceleration_amplitude_counts: tuple[int, int, int] = (300, 200, 500)
    weak_motion_angular_rate_amplitude_counts: tuple[int, int, int] = (150, 100, 250)
    weak_motion_frequency_hz: float = 0.8

    def __post_init__(self) -> None:
        for name, value in (
            ("freefall_start_sequence", self.freefall_start_sequence),
            ("freefall_end_sequence", self.freefall_end_sequence),
            ("impact_end_sequence", self.impact_end_sequence),
        ):
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative sequence")
        if not self.freefall_start_sequence < self.freefall_end_sequence < self.impact_end_sequence:
            raise ValueError("fall phases require freefall followed by a non-empty impact interval")
        if type(self.weak_motion_enabled) is not bool:
            raise ValueError("weak_motion_enabled must be boolean")
        if self.weak_motion_enabled:
            if (
                type(self.weak_motion_start_sequence) is not int
                or type(self.weak_motion_end_sequence) is not int
                or self.weak_motion_start_sequence < self.impact_end_sequence
                or self.weak_motion_end_sequence <= self.weak_motion_start_sequence
            ):
                raise ValueError("weak motion must follow impact and have a non-empty interval")
        elif self.weak_motion_start_sequence or self.weak_motion_end_sequence:
            raise ValueError("weak motion bounds must be unset when weak motion is disabled")
        if (
            isinstance(self.freefall_gain, bool)
            or not isinstance(self.freefall_gain, (int, float))
            or not math.isfinite(self.freefall_gain)
            or not 0 <= self.freefall_gain <= 1
        ):
            raise ValueError("freefall_gain must be between zero and one")
        for name, values, nonnegative in (
            ("rest_acceleration_counts", self.rest_acceleration_counts, False),
            ("rest_angular_rate_counts", self.rest_angular_rate_counts, False),
            ("impact_acceleration_counts", self.impact_acceleration_counts, False),
            ("impact_angular_rate_counts", self.impact_angular_rate_counts, False),
            ("weak_motion_acceleration_amplitude_counts", self.weak_motion_acceleration_amplitude_counts, True),
            ("weak_motion_angular_rate_amplitude_counts", self.weak_motion_angular_rate_amplitude_counts, True),
        ):
            _vector(name, values, nonnegative=nonnegative)
        if (
            isinstance(self.weak_motion_frequency_hz, bool)
            or not isinstance(self.weak_motion_frequency_hz, (int, float))
            or not math.isfinite(self.weak_motion_frequency_hz)
            or self.weak_motion_frequency_hz <= 0
        ):
            raise ValueError("weak motion frequency must be finite and positive")


DEFAULT_MOTION_PROFILES = (
    MotionProfile(MotionState.STANDING, (0, 0, 16000), (0, 0, 0), (40, 40, 60), (20, 20, 20), 0.25),
    MotionProfile(MotionState.WALKING, (0, 0, 16000), (0, 0, 0), (1800, 900, 2200), (1200, 900, 1500), 1.8),
    MotionProfile(MotionState.RUNNING, (0, 0, 16000), (0, 0, 0), (3500, 1800, 4200), (2500, 1800, 3000), 2.8),
    MotionProfile(MotionState.SITTING, (0, 0, 16000), (0, 0, 0), (100, 100, 150), (60, 60, 80), 0.3),
    MotionProfile(MotionState.LYING, (16000, 0, 0), (0, 0, 0), (80, 100, 100), (40, 40, 40), 0.25),
)


def fall_phase_at(config: FallTrajectoryConfig, sequence: int) -> FallPhase:
    if sequence < config.freefall_start_sequence:
        return FallPhase.PRE_EVENT
    if sequence < config.freefall_end_sequence:
        return FallPhase.FREEFALL
    if sequence < config.impact_end_sequence:
        return FallPhase.IMPACT
    if config.weak_motion_enabled and (
        config.weak_motion_start_sequence <= sequence < config.weak_motion_end_sequence
    ):
        return FallPhase.WEAK_MOTION
    return FallPhase.STILLNESS
