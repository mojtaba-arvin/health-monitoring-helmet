"""Deterministic synthetic CO/CO2 events, separate from BME280 measurements.

These fixtures exercise software contracts only. They are not gas sensors,
gas-leak detectors, occupational-safety alarms, or evidence of safe exposure.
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
_UNAVAILABLE_STATUSES = {
    InputStatus.FAULT,
    InputStatus.MISSING,
    InputStatus.INVALID,
    InputStatus.TRANSPORT_FAULT,
    InputStatus.DEVICE_FAULT,
    InputStatus.FIFO_OVERRUN,
}


class GasKind(str, Enum):
    """Distinct synthetic gas roles; both use parts per million in this model."""

    CARBON_MONOXIDE = "co"
    CARBON_DIOXIDE = "co2"


class GasEventShape(str, Enum):
    RAMP = "ramp"
    STEP = "step"
    PULSE = "pulse"


@dataclass(frozen=True)
class GasEventProfile:
    event_id: str
    start_sequence: int
    end_sequence: int
    peak_delta_ppm: float
    shape: GasEventShape

    def __post_init__(self) -> None:
        if not isinstance(self.event_id, str) or not self.event_id.strip():
            raise ValueError("event_id is required")
        if type(self.start_sequence) is not int or self.start_sequence < 0:
            raise ValueError("start_sequence must be a non-negative integer")
        if type(self.end_sequence) is not int or self.end_sequence <= self.start_sequence:
            raise ValueError("end_sequence must be greater than start_sequence")
        if (
            isinstance(self.peak_delta_ppm, bool)
            or not isinstance(self.peak_delta_ppm, (int, float))
            or not math.isfinite(self.peak_delta_ppm)
            or self.peak_delta_ppm <= 0
        ):
            raise ValueError("peak_delta_ppm must be finite and positive")
        if not isinstance(self.shape, GasEventShape):
            raise ValueError("shape must be GasEventShape")
        if self.shape is GasEventShape.PULSE and self.end_sequence - self.start_sequence < 3:
            raise ValueError("pulse events require at least three samples")


@dataclass(frozen=True)
class GasChannelConfig:
    kind: GasKind
    baseline_ppm: float
    maximum_ppm: float
    noise_amplitude_ppm: float
    uncertainty_ppm: float
    events: tuple[GasEventProfile, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.kind, GasKind):
            raise ValueError("kind must be GasKind")
        for name, value in (
            ("baseline_ppm", self.baseline_ppm),
            ("maximum_ppm", self.maximum_ppm),
            ("noise_amplitude_ppm", self.noise_amplitude_ppm),
            ("uncertainty_ppm", self.uncertainty_ppm),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise ValueError(f"{name} must be a finite number")
        if not 0 <= self.baseline_ppm <= self.maximum_ppm:
            raise ValueError("baseline_ppm must be within the channel bounds")
        if self.maximum_ppm <= 0:
            raise ValueError("maximum_ppm must be positive")
        if not 0 <= self.noise_amplitude_ppm <= self.maximum_ppm:
            raise ValueError("noise_amplitude_ppm must be within the channel bounds")
        if not 0 <= self.uncertainty_ppm <= self.maximum_ppm:
            raise ValueError("uncertainty_ppm must be within the channel bounds")
        if not isinstance(self.events, tuple) or any(
            not isinstance(event, GasEventProfile) for event in self.events
        ):
            raise ValueError("events must contain GasEventProfile values")
        event_ids = [event.event_id for event in self.events]
        if len(event_ids) != len(set(event_ids)):
            raise ValueError("event IDs must be unique within a gas channel")
        if any(event.peak_delta_ppm > self.maximum_ppm for event in self.events):
            raise ValueError("event peak exceeds the configured channel maximum")


@dataclass(frozen=True)
class GasFaultInjection:
    channel: GasKind
    sequence: int
    status: InputStatus

    def __post_init__(self) -> None:
        if not isinstance(self.channel, GasKind):
            raise ValueError("channel must be GasKind")
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("fault sequence must be non-negative")
        if not isinstance(self.status, InputStatus) or self.status not in _FAULT_STATUSES:
            raise ValueError("fault status must be an explicit non-valid InputStatus")


@dataclass(frozen=True)
class GasSimulationConfig:
    seed: int
    frame_count: int
    timestamp_step_us: int
    channels: tuple[GasChannelConfig, ...]
    faults: tuple[GasFaultInjection, ...] = ()
    configuration_id: int = 0
    scenario_label: str = "synthetic_environment"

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
        if self.scenario_label not in {
            "synthetic_environment",
            "synthetic_gas_leak",
            "synthetic_release",
        }:
            raise ValueError("scenario_label must identify an explicitly synthetic scenario")
        if not isinstance(self.channels, tuple) or any(
            not isinstance(channel, GasChannelConfig) for channel in self.channels
        ):
            raise ValueError("channels must contain GasChannelConfig values")
        kinds = [channel.kind for channel in self.channels]
        if set(kinds) != {GasKind.CARBON_MONOXIDE, GasKind.CARBON_DIOXIDE}:
            raise ValueError("exactly one CO and one CO2 channel are required")
        if len(kinds) != len(set(kinds)):
            raise ValueError("gas channel roles must be unique")
        for channel in self.channels:
            if any(event.end_sequence > self.frame_count for event in channel.events):
                raise ValueError("gas event interval exceeds frame_count")
        if not isinstance(self.faults, tuple) or any(
            not isinstance(fault, GasFaultInjection) for fault in self.faults
        ):
            raise ValueError("faults must contain GasFaultInjection values")
        fault_keys = [(fault.channel, fault.sequence) for fault in self.faults]
        if len(fault_keys) != len(set(fault_keys)):
            raise ValueError("gas fault channel/sequence pairs must be unique")
        if any(fault.sequence >= self.frame_count for fault in self.faults):
            raise ValueError("gas fault sequence is outside frame_count")
        if any(fault.channel not in kinds for fault in self.faults):
            raise ValueError("gas fault references an unconfigured channel")


@dataclass(frozen=True)
class GasObservation:
    channel: GasKind
    role: str
    unit: str
    value_ppm: float | None
    timestamp_us: int
    sequence: int
    status: InputStatus
    uncertainty_ppm: float
    source: str
    evidence_class: str
    configuration_id: int


@dataclass(frozen=True)
class GasGroundTruth:
    channel: GasKind
    event_active: bool
    event_delta_ppm: float


@dataclass(frozen=True)
class GasFrame:
    sequence: int
    timestamp_us: int
    observations: tuple[GasObservation, ...]
    ground_truth: tuple[GasGroundTruth, ...]


@dataclass(frozen=True)
class GasSimulation:
    seed: int
    timestamp_step_us: int
    configuration_id: int
    scenario_label: str
    frames: tuple[GasFrame, ...]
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


def _event_delta(event: GasEventProfile, sequence: int) -> float:
    if not event.start_sequence <= sequence < event.end_sequence:
        return 0.0
    span = event.end_sequence - event.start_sequence
    position = sequence - event.start_sequence
    if event.shape is GasEventShape.STEP:
        scale = 1.0
    elif event.shape is GasEventShape.RAMP:
        scale = (position + 1) / span
    else:
        phase = position / max(1, span - 1)
        scale = 1.0 - abs((2.0 * phase) - 1.0)
    return event.peak_delta_ppm * scale


def generate_environment_events(config: GasSimulationConfig) -> GasSimulation:
    """Generate bounded synthetic CO/CO2 observations and separate event truth."""

    if not isinstance(config, GasSimulationConfig):
        raise ValueError("config must be GasSimulationConfig")
    generator = _XorShift64Star(config.seed)
    fault_map = {
        (fault.channel, fault.sequence): fault.status for fault in config.faults
    }
    frames: list[GasFrame] = []

    for sequence in range(config.frame_count):
        timestamp_us = sequence * config.timestamp_step_us
        observations: list[GasObservation] = []
        truth: list[GasGroundTruth] = []

        for channel in config.channels:
            random_value = generator.unit_interval()
            event_delta = sum(
                _event_delta(event, sequence) for event in channel.events
            )
            noise = (
                (2.0 * random_value - 1.0) * channel.noise_amplitude_ppm
            )
            value = max(
                0.0,
                min(channel.maximum_ppm, channel.baseline_ppm + event_delta + noise),
            )
            status = fault_map.get((channel.kind, sequence), InputStatus.VALID)
            if status in _UNAVAILABLE_STATUSES:
                observed_value = None
            elif status is InputStatus.SATURATED:
                observed_value = channel.maximum_ppm
            else:
                observed_value = value

            observations.append(
                GasObservation(
                    channel=channel.kind,
                    role=channel.kind.value,
                    unit="ppm",
                    value_ppm=observed_value,
                    timestamp_us=timestamp_us,
                    sequence=sequence,
                    status=status,
                    uncertainty_ppm=channel.uncertainty_ppm,
                    source="SIMULATED",
                    evidence_class="synthetic",
                    configuration_id=config.configuration_id,
                )
            )
            truth.append(
                GasGroundTruth(
                    channel=channel.kind,
                    event_active=event_delta > 0.0,
                    event_delta_ppm=event_delta,
                )
            )

        frames.append(
            GasFrame(
                sequence=sequence,
                timestamp_us=timestamp_us,
                observations=tuple(observations),
                ground_truth=tuple(truth),
            )
        )

    return GasSimulation(
        seed=config.seed,
        timestamp_step_us=config.timestamp_step_us,
        configuration_id=config.configuration_id,
        scenario_label=config.scenario_label,
        frames=tuple(frames),
    )


def serialize_frame_json(frame: GasFrame) -> str:
    """Serialize observations only; latent event ground truth is never exported."""

    if not isinstance(frame, GasFrame):
        raise ValueError("frame must be GasFrame")
    payload = {
        "sequence": frame.sequence,
        "timestamp_us": frame.timestamp_us,
        "source": "SIMULATED",
        "evidence_class": "synthetic",
        "observations": [
            {
                "channel": item.channel.value,
                "role": item.role,
                "unit": item.unit,
                "value": item.value_ppm,
                "timestamp_us": item.timestamp_us,
                "sequence": item.sequence,
                "status": item.status.value,
                "uncertainty_ppm": item.uncertainty_ppm,
                "source": item.source,
                "evidence_class": item.evidence_class,
                "configuration_id": item.configuration_id,
            }
            for item in frame.observations
        ],
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
