"""Seeded red/infrared PPG waveform fixtures using the raw HAL sample contract."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum

from sim.physiology.ppg import (
    INFRARED_WAVELENGTH_NM,
    RED_WAVELENGTH_NM,
    SyntheticRatioMapping,
    SyntheticRatioTarget,
    make_synthetic_ratio_target,
    ppg_pulse_morphology,
)
from sim.signals.model import ChannelRead, InputStatus, PpgSample, SampleMetadata

_U32_MAX = 0xFFFFFFFF
_U64_MAX = 0xFFFFFFFFFFFFFFFF
_GENERATOR_VERSION = "ppg-waveform-v1"
_UNAVAILABLE_STATUSES = {
    InputStatus.FAULT,
    InputStatus.MISSING,
    InputStatus.TRANSPORT_FAULT,
    InputStatus.DEVICE_FAULT,
}


class PpgContactQuality(str, Enum):
    GOOD = "good"
    DEGRADED = "degraded"
    POOR = "poor"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class PpgContactEvent:
    start_sequence: int
    end_sequence: int
    quality: PpgContactQuality

    def __post_init__(self) -> None:
        if type(self.start_sequence) is not int or self.start_sequence < 0:
            raise ValueError("contact event start must be a non-negative sequence")
        if type(self.end_sequence) is not int or self.end_sequence <= self.start_sequence:
            raise ValueError("contact event end must be greater than its start")
        if not isinstance(self.quality, PpgContactQuality):
            raise ValueError("contact event quality must be PpgContactQuality")


@dataclass(frozen=True)
class PpgChannelFault:
    channel: str
    sequence: int
    status: InputStatus

    def __post_init__(self) -> None:
        if not isinstance(self.channel, str) or self.channel not in {"red", "infrared"}:
            raise ValueError("fault channel must be red or infrared")
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("fault sequence must be non-negative")
        if not isinstance(self.status, InputStatus) or self.status in {
            InputStatus.VALID,
            InputStatus.SATURATED,
        }:
            raise ValueError("fault status must be a non-valid, non-saturation InputStatus")


@dataclass(frozen=True)
class PpgWaveformConfig:
    seed: int
    frame_count: int
    sampling_rate_hz: int
    pulse_rate_bpm: float
    configuration_id: int = 1
    red_channel_id: int = 1
    infrared_channel_id: int = 2
    red_led_slot_id: int = 1
    infrared_led_slot_id: int = 2
    red_baseline_counts: int = 1_000_000
    infrared_baseline_counts: int = 800_000
    red_pulse_amplitude_counts: int = 100_000
    infrared_pulse_amplitude_counts: int = 80_000
    red_ambient_light_offset_counts: int = 0
    infrared_ambient_light_offset_counts: int = 0
    thermal_noise_stddev_counts: float = 0.0
    motion_artifact_amplitude_counts: int = 0
    motion_artifact_frequency_hz: float = 2.0
    motion_artifact_start_sequence: int = 0
    motion_artifact_end_sequence: int = 0
    red_motion_gain: float = 1.0
    infrared_motion_gain: float = 1.0
    saturation_sequences: tuple[int, ...] = ()
    saturation_channels: tuple[str, ...] = ("red", "infrared")
    contact_quality: PpgContactQuality = PpgContactQuality.GOOD
    contact_events: tuple[PpgContactEvent, ...] = ()
    faults: tuple[PpgChannelFault, ...] = ()
    ratio_mapping: SyntheticRatioMapping = field(default_factory=SyntheticRatioMapping)
    scenario_version: int = 1

    def __post_init__(self) -> None:
        if type(self.seed) is not int or not 0 <= self.seed <= _U64_MAX:
            raise ValueError("seed must be an unsigned 64-bit integer")
        if type(self.frame_count) is not int or not 1 <= self.frame_count <= 4096:
            raise ValueError("frame_count must be between 1 and 4096")
        if type(self.sampling_rate_hz) is not int or not 25 <= self.sampling_rate_hz <= 500:
            raise ValueError("sampling_rate_hz must be between 25 and 500")
        if (
            isinstance(self.pulse_rate_bpm, bool)
            or not isinstance(self.pulse_rate_bpm, (int, float))
            or not math.isfinite(self.pulse_rate_bpm)
            or not 30 <= self.pulse_rate_bpm <= 200
            or self.pulse_rate_bpm / 60 >= self.sampling_rate_hz / 2
        ):
            raise ValueError("pulse_rate_bpm must be finite, bounded, and below Nyquist")
        if type(self.configuration_id) is not int or not 0 <= self.configuration_id <= _U32_MAX:
            raise ValueError("configuration_id must be an unsigned 32-bit integer")
        if type(self.scenario_version) is not int or self.scenario_version < 1:
            raise ValueError("scenario_version must be positive")
        if self.red_channel_id == self.infrared_channel_id:
            raise ValueError("red and infrared channel IDs must be distinct")
        if self.red_led_slot_id == self.infrared_led_slot_id:
            raise ValueError("red and infrared LED slot IDs must be distinct")
        for name, value in (
            ("red_channel_id", self.red_channel_id),
            ("infrared_channel_id", self.infrared_channel_id),
            ("red_led_slot_id", self.red_led_slot_id),
            ("infrared_led_slot_id", self.infrared_led_slot_id),
        ):
            if type(value) is not int or not 0 <= value <= 0xFF:
                raise ValueError(f"{name} must fit in an unsigned 8-bit integer")
        for name, value in (
            ("red_baseline_counts", self.red_baseline_counts),
            ("infrared_baseline_counts", self.infrared_baseline_counts),
            ("red_pulse_amplitude_counts", self.red_pulse_amplitude_counts),
            ("infrared_pulse_amplitude_counts", self.infrared_pulse_amplitude_counts),
            ("red_ambient_light_offset_counts", self.red_ambient_light_offset_counts),
            ("infrared_ambient_light_offset_counts", self.infrared_ambient_light_offset_counts),
            ("motion_artifact_amplitude_counts", self.motion_artifact_amplitude_counts),
        ):
            if type(value) is not int or not 0 <= value <= _U32_MAX:
                raise ValueError(f"{name} must be an unsigned 32-bit integer")
        if self.red_pulse_amplitude_counts == 0 or self.infrared_pulse_amplitude_counts == 0:
            raise ValueError("both optical channels require positive pulse amplitude")
        if (
            isinstance(self.thermal_noise_stddev_counts, bool)
            or not isinstance(self.thermal_noise_stddev_counts, (int, float))
            or not math.isfinite(self.thermal_noise_stddev_counts)
            or not 0 <= self.thermal_noise_stddev_counts <= 100_000
        ):
            raise ValueError("thermal noise standard deviation must be between 0 and 100000")
        for name, value in (
            ("motion_artifact_frequency_hz", self.motion_artifact_frequency_hz),
            ("red_motion_gain", self.red_motion_gain),
            ("infrared_motion_gain", self.infrared_motion_gain),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name} must be finite numeric data")
        if not 0 < self.motion_artifact_frequency_hz < self.sampling_rate_hz / 2:
            raise ValueError("motion artifact frequency must be positive and below Nyquist")
        if self.red_motion_gain < 0 or self.infrared_motion_gain < 0:
            raise ValueError("channel motion gains cannot be negative")
        if (
            type(self.motion_artifact_start_sequence) is not int
            or type(self.motion_artifact_end_sequence) is not int
            or not 0 <= self.motion_artifact_start_sequence <= self.frame_count
            or not 0 <= self.motion_artifact_end_sequence <= self.frame_count
        ):
            raise ValueError("motion artifact sequence bounds are outside the replay")
        if self.motion_artifact_amplitude_counts and (
            self.motion_artifact_end_sequence <= self.motion_artifact_start_sequence
        ):
            raise ValueError("enabled motion artifacts require a non-empty sequence interval")
        if not isinstance(self.contact_quality, PpgContactQuality):
            raise ValueError("contact_quality must be PpgContactQuality")
        if not isinstance(self.ratio_mapping, SyntheticRatioMapping):
            raise ValueError("ratio_mapping must be SyntheticRatioMapping")

        if not isinstance(self.saturation_sequences, tuple):
            raise ValueError("saturation_sequences must be a tuple")
        if any(type(seq) is not int or not 0 <= seq < self.frame_count for seq in self.saturation_sequences):
            raise ValueError("saturation sequence is outside the replay")
        if len(set(self.saturation_sequences)) != len(self.saturation_sequences):
            raise ValueError("saturation sequences must be unique")
        if not isinstance(self.saturation_channels, tuple) or not self.saturation_channels:
            raise ValueError("saturation_channels must be a non-empty tuple")
        if any(not isinstance(channel, str) or channel not in {"red", "infrared"} for channel in self.saturation_channels):
            raise ValueError("saturation_channels must contain red/infrared names")
        if len(set(self.saturation_channels)) != len(self.saturation_channels):
            raise ValueError("saturation_channels must contain distinct names")

        if not isinstance(self.contact_events, tuple) or any(
            not isinstance(event, PpgContactEvent) for event in self.contact_events
        ):
            raise ValueError("contact_events must contain PpgContactEvent values")
        ordered_events = sorted(self.contact_events, key=lambda event: event.start_sequence)
        previous_end = -1
        for event in ordered_events:
            if event.end_sequence > self.frame_count or event.start_sequence < previous_end:
                raise ValueError("contact events must be in-range and non-overlapping")
            previous_end = event.end_sequence

        if not isinstance(self.faults, tuple) or any(
            not isinstance(fault, PpgChannelFault) for fault in self.faults
        ):
            raise ValueError("faults must contain PpgChannelFault values")
        fault_keys = [(fault.channel, fault.sequence) for fault in self.faults]
        if len(set(fault_keys)) != len(fault_keys):
            raise ValueError("channel fault injections must be unique")
        if any(fault.sequence >= self.frame_count for fault in self.faults):
            raise ValueError("fault sequence is outside the replay")
        saturation_keys = {
            (channel, sequence)
            for channel in self.saturation_channels
            for sequence in self.saturation_sequences
        }
        if saturation_keys.intersection(fault_keys):
            raise ValueError("a channel/sequence cannot have both saturation and fault injection")

        noise_bound = math.ceil(6 * self.thermal_noise_stddev_counts)
        motion_bound = math.ceil(
            self.motion_artifact_amplitude_counts
            * max(self.red_motion_gain, self.infrared_motion_gain)
        )
        for name, baseline, amplitude, ambient in (
            ("red", self.red_baseline_counts, self.red_pulse_amplitude_counts, self.red_ambient_light_offset_counts),
            ("infrared", self.infrared_baseline_counts, self.infrared_pulse_amplitude_counts, self.infrared_ambient_light_offset_counts),
        ):
            if baseline - noise_bound - motion_bound < 0:
                raise ValueError(f"{name} channel can underflow its raw-count range")
            if baseline + amplitude + ambient + noise_bound + motion_bound > _U32_MAX:
                raise ValueError(f"{name} channel can overflow its raw-count range")


@dataclass(frozen=True)
class PpgEstimatorInput:
    """Only observable HAL-shaped data; latent generator truth is deliberately absent."""

    timestamp_us: int
    sequence: int
    red: ChannelRead[PpgSample]
    infrared: ChannelRead[PpgSample]
    contact_quality: PpgContactQuality


@dataclass(frozen=True)
class PpgLatentTruth:
    """Generator-only labels kept outside PpgEstimatorInput."""

    seed: int
    scenario_version: int
    pulse_rate_bpm: float
    pulse_phase: float
    pulse_shape: float
    red_pulse_component_counts: float
    infrared_pulse_component_counts: float
    red_thermal_noise_counts: float
    infrared_thermal_noise_counts: float
    motion_artifact_active: bool
    motion_artifact_counts: float
    red_ambient_light_offset_counts: int
    infrared_ambient_light_offset_counts: int
    saturated_channels: tuple[str, ...]
    contact_quality: PpgContactQuality


@dataclass(frozen=True)
class PpgWaveformFrame:
    estimator_input: PpgEstimatorInput
    latent_truth: PpgLatentTruth


@dataclass(frozen=True)
class PpgWaveformResult:
    generator_version: str
    seed: int
    sampling_rate_hz: int
    red_wavelength_nm: int
    infrared_wavelength_nm: int
    frames: tuple[PpgWaveformFrame, ...]
    ratio_target: SyntheticRatioTarget
    evidence_scope: str = "SOFTWARE_SIMULATION_ONLY"

    def __post_init__(self) -> None:
        if self.generator_version != _GENERATOR_VERSION:
            raise ValueError("generator version must match the pinned software fixture")
        if type(self.seed) is not int or not 0 <= self.seed <= _U64_MAX:
            raise ValueError("result seed must be an unsigned 64-bit integer")
        if type(self.sampling_rate_hz) is not int or not 25 <= self.sampling_rate_hz <= 500:
            raise ValueError("result sampling rate is outside the supported range")
        if (
            self.red_wavelength_nm != RED_WAVELENGTH_NM
            or self.infrared_wavelength_nm != INFRARED_WAVELENGTH_NM
        ):
            raise ValueError("result optical wavelengths must remain the pinned red/infrared pair")
        if not isinstance(self.frames, tuple) or any(
            not isinstance(frame, PpgWaveformFrame) for frame in self.frames
        ):
            raise ValueError("result frames must be a tuple of PpgWaveformFrame values")
        if not isinstance(self.ratio_target, SyntheticRatioTarget):
            raise ValueError("result ratio target must be SyntheticRatioTarget")
        if self.ratio_target.verification_status != "UNVERIFIED":
            raise ValueError("simulation results cannot upgrade synthetic ratio verification")
        if self.evidence_scope != "SOFTWARE_SIMULATION_ONLY":
            raise ValueError("simulation results cannot be promoted to clinical, physical, or HIL evidence")

    @property
    def estimator_inputs(self) -> tuple[PpgEstimatorInput, ...]:
        return tuple(frame.estimator_input for frame in self.frames)


class _XorShift64Star:
    """Fixed PRNG with a Box-Muller normal sampler independent of random.Random."""

    def __init__(self, seed: int) -> None:
        self._state = seed if seed else 0x9E3779B97F4A7C15

    def next_u64(self) -> int:
        value = self._state
        value ^= value >> 12
        value ^= (value << 25) & _U64_MAX
        value ^= value >> 27
        self._state = value & _U64_MAX
        return (self._state * 0x2545F4914F6CDD1D) & _U64_MAX

    def uniform(self) -> float:
        return (self.next_u64() >> 11) / float(1 << 53)

    def normal(self) -> float:
        first = max(self.uniform(), 1.0 / float(1 << 53))
        second = self.uniform()
        return math.sqrt(-2.0 * math.log(first)) * math.cos(2.0 * math.pi * second)


def _contact_quality(config: PpgWaveformConfig, sequence: int) -> PpgContactQuality:
    for event in config.contact_events:
        if event.start_sequence <= sequence < event.end_sequence:
            return event.quality
    return config.contact_quality


def _channel_read(sample: PpgSample, status: InputStatus) -> ChannelRead[PpgSample]:
    if status in _UNAVAILABLE_STATUSES:
        return ChannelRead(sample=None, unavailable_status=status)
    return ChannelRead(sample=sample)


def generate_ppg_waveform(config: PpgWaveformConfig) -> PpgWaveformResult:
    """Generate bounded, seeded optical samples with separate latent truth."""
    if not isinstance(config, PpgWaveformConfig):
        raise ValueError("config must be PpgWaveformConfig")
    generator = _XorShift64Star(config.seed)
    faults = {(fault.channel, fault.sequence): fault.status for fault in config.faults}
    saturation_sequences = set(config.saturation_sequences)
    frames: list[PpgWaveformFrame] = []

    for sequence in range(config.frame_count):
        timestamp_us = (sequence * 1_000_000) // config.sampling_rate_hz
        time_seconds = sequence / config.sampling_rate_hz
        pulse_phase = ((time_seconds * config.pulse_rate_bpm) / 60.0) % 1.0
        pulse_shape = ppg_pulse_morphology(pulse_phase)

        # Always consume both noise draws, independent of channel fault/saturation.
        red_noise = generator.normal() * config.thermal_noise_stddev_counts
        infrared_noise = generator.normal() * config.thermal_noise_stddev_counts
        motion_active = (
            config.motion_artifact_amplitude_counts > 0
            and config.motion_artifact_start_sequence <= sequence < config.motion_artifact_end_sequence
        )
        motion = (
            config.motion_artifact_amplitude_counts
            * math.sin(2.0 * math.pi * config.motion_artifact_frequency_hz * time_seconds)
            if motion_active
            else 0.0
        )
        red_pulse = config.red_pulse_amplitude_counts * pulse_shape
        infrared_pulse = config.infrared_pulse_amplitude_counts * pulse_shape
        red_value = (
            config.red_baseline_counts
            + config.red_ambient_light_offset_counts
            + red_pulse
            + red_noise
            + motion * config.red_motion_gain
        )
        infrared_value = (
            config.infrared_baseline_counts
            + config.infrared_ambient_light_offset_counts
            + infrared_pulse
            + infrared_noise
            + motion * config.infrared_motion_gain
        )
        red_status = faults.get(("red", sequence), InputStatus.VALID)
        infrared_status = faults.get(("infrared", sequence), InputStatus.VALID)
        red_saturated = sequence in saturation_sequences and "red" in config.saturation_channels
        infrared_saturated = sequence in saturation_sequences and "infrared" in config.saturation_channels
        if red_saturated:
            red_status, red_value = InputStatus.SATURATED, _U32_MAX
        if infrared_saturated:
            infrared_status, infrared_value = InputStatus.SATURATED, _U32_MAX

        red_sample = PpgSample(
            metadata=SampleMetadata(timestamp_us, sequence, red_status),
            channel_id=config.red_channel_id,
            led_slot_id=config.red_led_slot_id,
            raw_count=max(0, min(_U32_MAX, int(round(red_value)))),
            configuration_id=config.configuration_id,
        )
        infrared_sample = PpgSample(
            metadata=SampleMetadata(timestamp_us, sequence, infrared_status),
            channel_id=config.infrared_channel_id,
            led_slot_id=config.infrared_led_slot_id,
            raw_count=max(0, min(_U32_MAX, int(round(infrared_value)))),
            configuration_id=config.configuration_id,
        )
        quality = _contact_quality(config, sequence)
        estimator_input = PpgEstimatorInput(
            timestamp_us=timestamp_us,
            sequence=sequence,
            red=_channel_read(red_sample, red_status),
            infrared=_channel_read(infrared_sample, infrared_status),
            contact_quality=quality,
        )
        latent_truth = PpgLatentTruth(
            seed=config.seed,
            scenario_version=config.scenario_version,
            pulse_rate_bpm=float(config.pulse_rate_bpm),
            pulse_phase=pulse_phase,
            pulse_shape=pulse_shape,
            red_pulse_component_counts=red_pulse,
            infrared_pulse_component_counts=infrared_pulse,
            red_thermal_noise_counts=red_noise,
            infrared_thermal_noise_counts=infrared_noise,
            motion_artifact_active=motion_active,
            motion_artifact_counts=motion,
            red_ambient_light_offset_counts=config.red_ambient_light_offset_counts,
            infrared_ambient_light_offset_counts=config.infrared_ambient_light_offset_counts,
            saturated_channels=tuple(
                channel for channel, saturated in (("red", red_saturated), ("infrared", infrared_saturated))
                if saturated
            ),
            contact_quality=quality,
        )
        frames.append(PpgWaveformFrame(estimator_input, latent_truth))

    ratio_target = make_synthetic_ratio_target(
        config.red_pulse_amplitude_counts,
        config.infrared_pulse_amplitude_counts,
        config.ratio_mapping,
    )
    return PpgWaveformResult(
        generator_version=_GENERATOR_VERSION,
        seed=config.seed,
        sampling_rate_hz=config.sampling_rate_hz,
        red_wavelength_nm=RED_WAVELENGTH_NM,
        infrared_wavelength_nm=INFRARED_WAVELENGTH_NM,
        frames=tuple(frames),
        ratio_target=ratio_target,
    )
