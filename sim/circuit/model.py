"""Deterministic software-only circuit behavior models.

Inputs are explicit, source-revision-pinned simulation assumptions. Outputs are
synthetic evidence only; this module does not model a validated battery,
physical ADC, analog front end, or measured hardware performance.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from enum import Enum

_U64_MASK = 0xFFFFFFFFFFFFFFFF
_NONZERO_SEED = 0x9E3779B97F4A7C15
_MULTIPLIER = 0x2545F4914F6CDD1D
_MODEL_VERSION = "circuit-behavior-v1"
_EVIDENCE_LEVEL = "SIMULATED"
_LIMITATIONS = (
    "Synthetic behavioral simulation only; not a physical circuit or battery model.",
    "No measured ADC accuracy, analog performance, battery runtime, or hardware validation is established.",
    "All electrical inputs are explicit scenario assumptions, not inferred component specifications.",
)


def _finite_number(name: str, value: object, *, minimum: float | None = None) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")


def _source_revision(name: str, value: str) -> None:
    if not isinstance(value, str) or len(value) not in {40, 64}:
        raise ValueError(f"{name} must be an immutable 40- or 64-character source revision")
    if any(char not in "0123456789abcdef" for char in value.lower()):
        raise ValueError(f"{name} must be a hexadecimal source revision")


class PowerState(str, Enum):
    ACTIVE = "active"
    SLEEP = "sleep"
    TRANSMIT = "transmit"


@dataclass(frozen=True)
class AdcConfig:
    resolution_bits: int
    reference_voltage_v: float
    thermal_noise_stddev_lsb: float
    supply_coupling_v_per_v: float | None

    def __post_init__(self) -> None:
        if type(self.resolution_bits) is not int or not 1 <= self.resolution_bits <= 24:
            raise ValueError("ADC resolution_bits must be between 1 and 24")
        _finite_number("ADC reference_voltage_v", self.reference_voltage_v, minimum=0.0)
        if self.reference_voltage_v == 0:
            raise ValueError("ADC reference_voltage_v must be positive")
        _finite_number("thermal_noise_stddev_lsb", self.thermal_noise_stddev_lsb, minimum=0.0)
        if self.supply_coupling_v_per_v is not None:
            _finite_number("supply_coupling_v_per_v", self.supply_coupling_v_per_v)


@dataclass(frozen=True)
class SensorBiasConfig:
    offset_v: float
    random_stddev_v: float

    def __post_init__(self) -> None:
        _finite_number("sensor bias offset_v", self.offset_v)
        _finite_number("sensor bias random_stddev_v", self.random_stddev_v, minimum=0.0)


@dataclass(frozen=True)
class PowerProfile:
    active_ma: float
    sleep_ma: float
    transmit_ma: float

    def __post_init__(self) -> None:
        for name, value in (
            ("active_ma", self.active_ma),
            ("sleep_ma", self.sleep_ma),
            ("transmit_ma", self.transmit_ma),
        ):
            _finite_number(name, value, minimum=0.0)

    def current_for(self, state: PowerState) -> float:
        if state is PowerState.ACTIVE:
            return float(self.active_ma)
        if state is PowerState.SLEEP:
            return float(self.sleep_ma)
        if state is PowerState.TRANSMIT:
            return float(self.transmit_ma)
        raise ValueError(f"unsupported power state: {state}")


@dataclass(frozen=True)
class SupplyDropConfig:
    nominal_voltage_v: float
    internal_resistance_ohm: float

    def __post_init__(self) -> None:
        _finite_number("nominal_voltage_v", self.nominal_voltage_v, minimum=0.0)
        if self.nominal_voltage_v == 0:
            raise ValueError("nominal_voltage_v must be positive")
        _finite_number("internal_resistance_ohm", self.internal_resistance_ohm, minimum=0.0)


@dataclass(frozen=True)
class DeviceCircuitProfile:
    device_id: str
    profile_id: str
    profile_revision: int
    source_revision: str
    signal_voltage_v: tuple[float, ...]
    power_states: tuple[PowerState, ...]
    adc: AdcConfig
    bias: SensorBiasConfig
    power: PowerProfile

    def __post_init__(self) -> None:
        if not isinstance(self.device_id, str) or not self.device_id.strip():
            raise ValueError("device_id must be a non-empty string")
        if not isinstance(self.profile_id, str) or not self.profile_id.strip():
            raise ValueError("profile_id must be a non-empty string")
        if type(self.profile_revision) is not int or self.profile_revision < 1:
            raise ValueError("profile_revision must be a positive integer")
        _source_revision("profile source revision", self.source_revision)
        if not isinstance(self.signal_voltage_v, tuple) or not self.signal_voltage_v:
            raise ValueError("signal_voltage_v must be a non-empty tuple")
        for value in self.signal_voltage_v:
            _finite_number("signal_voltage_v item", value)
        if not isinstance(self.power_states, tuple) or not self.power_states:
            raise ValueError("power_states must be a non-empty tuple")
        if any(not isinstance(state, PowerState) for state in self.power_states):
            raise ValueError("power_states must contain explicit PowerState values")
        if not isinstance(self.adc, AdcConfig):
            raise ValueError("adc must be AdcConfig")
        if not isinstance(self.bias, SensorBiasConfig):
            raise ValueError("bias must be SensorBiasConfig")
        if not isinstance(self.power, PowerProfile):
            raise ValueError("power must be PowerProfile")


def _validate_simulation_window(seed: int, frame_count: int, timestamp_step_us: int) -> None:
    if type(seed) is not int or not 0 <= seed <= _U64_MASK:
        raise ValueError("seed must be an unsigned 64-bit integer")
    if type(frame_count) is not int or not 1 <= frame_count <= 4096:
        raise ValueError("frame_count must be between 1 and 4096")
    if type(timestamp_step_us) is not int or timestamp_step_us <= 0:
        raise ValueError("timestamp_step_us must be a positive integer")
    if (frame_count - 1) * timestamp_step_us > _U64_MASK:
        raise ValueError("fixture timestamps exceed unsigned 64-bit range")


def _validate_device_profiles(
    devices: tuple[DeviceCircuitProfile, ...],
    frame_count: int,
) -> None:
    if not isinstance(devices, tuple) or not devices:
        raise ValueError("at least one device profile is required")
    if any(not isinstance(device, DeviceCircuitProfile) for device in devices):
        raise ValueError("devices must contain DeviceCircuitProfile values")
    identifiers = [device.device_id for device in devices]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("device_id values must be unique")
    for device in devices:
        if len(device.signal_voltage_v) != frame_count:
            raise ValueError(f"{device.device_id} signal sequence must match frame_count")
        if len(device.power_states) != frame_count:
            raise ValueError(f"{device.device_id} power-state sequence must match frame_count")


@dataclass(frozen=True)
class CircuitSimulationConfig:
    seed: int
    frame_count: int
    timestamp_step_us: int
    supply: SupplyDropConfig
    devices: tuple[DeviceCircuitProfile, ...]

    def __post_init__(self) -> None:
        _validate_simulation_window(self.seed, self.frame_count, self.timestamp_step_us)
        if not isinstance(self.supply, SupplyDropConfig):
            raise ValueError("supply must be SupplyDropConfig")
        _validate_device_profiles(self.devices, self.frame_count)


@dataclass(frozen=True)
class DeviceCircuitFrame:
    device_id: str
    power_state: PowerState
    current_ma: float
    signal_voltage_v: float
    sensor_bias_v: float
    thermal_noise_v: float
    supply_coupling_v_per_v: float | None
    supply_effect_v: float | None
    adc_input_voltage_v: float | None
    adc_code: int | None
    saturated: bool
    status: str


@dataclass(frozen=True)
class CircuitFrame:
    sequence: int
    timestamp_us: int
    total_current_ma: float
    supply_drop_v: float
    supply_terminal_voltage_v: float
    devices: tuple[DeviceCircuitFrame, ...]


@dataclass(frozen=True)
class CircuitSimulationResult:
    seed: int
    model_version: str
    evidence_level: str
    profile_source_revisions: tuple[tuple[str, str, int], ...]
    frames: tuple[CircuitFrame, ...]
    limitations: tuple[str, ...]


class _XorShift64Star:
    """Fixed PRNG so replay does not depend on random-module implementation details."""

    def __init__(self, seed: int) -> None:
        self._state = seed if seed != 0 else _NONZERO_SEED

    def next_u64(self) -> int:
        value = self._state
        value ^= value >> 12
        value ^= (value << 25) & _U64_MASK
        value ^= value >> 27
        self._state = value & _U64_MASK
        return (self._state * _MULTIPLIER) & _U64_MASK

    def normal(self) -> float:
        # Box-Muller with open-interval uniforms; each device/stream has its own PRNG.
        denominator = float((1 << 53) + 1)
        u1 = ((self.next_u64() >> 11) + 1) / denominator
        u2 = (self.next_u64() >> 11) / float(1 << 53)
        return math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)


def _stream_seed(seed: int, device_id: str, stream: str) -> int:
    payload = f"{seed}\0{device_id}\0{stream}".encode("utf-8")
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big")


def _prepare_device_streams(
    config: CircuitSimulationConfig,
) -> tuple[dict[str, float], dict[str, _XorShift64Star], tuple[tuple[str, str, int], ...]]:
    bias_generators = {
        device.device_id: _XorShift64Star(_stream_seed(config.seed, device.device_id, "bias"))
        for device in config.devices
    }
    noise_generators = {
        device.device_id: _XorShift64Star(_stream_seed(config.seed, device.device_id, "thermal"))
        for device in config.devices
    }
    device_biases = {
        device.device_id: device.bias.offset_v
        + bias_generators[device.device_id].normal() * device.bias.random_stddev_v
        for device in config.devices
    }
    profile_revisions = tuple(
        (device.device_id, device.source_revision, device.profile_revision)
        for device in config.devices
    )
    return device_biases, noise_generators, profile_revisions


def _simulate_device_frame(
    device: DeviceCircuitProfile,
    sequence: int,
    current_ma: float,
    supply_drop_v: float,
    bias_v: float,
    noise_generator: _XorShift64Star,
) -> DeviceCircuitFrame:
    signal_voltage_v = float(device.signal_voltage_v[sequence])
    max_code = (1 << device.adc.resolution_bits) - 1
    noise_stddev_v = (
        device.adc.thermal_noise_stddev_lsb
        * device.adc.reference_voltage_v
        / max_code
    )
    thermal_noise_v = noise_generator.normal() * noise_stddev_v
    coupling = device.adc.supply_coupling_v_per_v
    if coupling is None:
        supply_effect_v = None
        adc_input_voltage_v = None
        adc_code = None
        saturated = False
        status = "unknown_supply_coupling"
    else:
        supply_effect_v = supply_drop_v * coupling
        adc_input_voltage_v = signal_voltage_v + bias_v + supply_effect_v + thermal_noise_v
        unbounded_code = math.floor(
            (adc_input_voltage_v / device.adc.reference_voltage_v) * max_code + 0.5
        )
        saturated = unbounded_code < 0 or unbounded_code > max_code
        adc_code = min(max(unbounded_code, 0), max_code)
        status = "saturated" if saturated else "valid"

    return DeviceCircuitFrame(
        device_id=device.device_id,
        power_state=device.power_states[sequence],
        current_ma=current_ma,
        signal_voltage_v=signal_voltage_v,
        sensor_bias_v=bias_v,
        thermal_noise_v=thermal_noise_v,
        supply_coupling_v_per_v=coupling,
        supply_effect_v=supply_effect_v,
        adc_input_voltage_v=adc_input_voltage_v,
        adc_code=adc_code,
        saturated=saturated,
        status=status,
    )


def _simulate_frame(
    config: CircuitSimulationConfig,
    sequence: int,
    device_biases: dict[str, float],
    noise_generators: dict[str, _XorShift64Star],
) -> CircuitFrame:
    currents = tuple(
        device.power.current_for(device.power_states[sequence])
        for device in config.devices
    )
    total_current_ma = math.fsum(currents)
    supply_drop_v = (total_current_ma / 1000.0) * config.supply.internal_resistance_ohm
    supply_terminal_voltage_v = config.supply.nominal_voltage_v - supply_drop_v
    if not math.isfinite(supply_terminal_voltage_v) or supply_terminal_voltage_v <= 0:
        raise ValueError("declared load makes supply terminal voltage non-positive")

    device_frames = tuple(
        _simulate_device_frame(
            device,
            sequence,
            current_ma,
            supply_drop_v,
            device_biases[device.device_id],
            noise_generators[device.device_id],
        )
        for device, current_ma in zip(config.devices, currents)
    )
    return CircuitFrame(
        sequence=sequence,
        timestamp_us=sequence * config.timestamp_step_us,
        total_current_ma=total_current_ma,
        supply_drop_v=supply_drop_v,
        supply_terminal_voltage_v=supply_terminal_voltage_v,
        devices=device_frames,
    )


def simulate_circuit(config: CircuitSimulationConfig) -> CircuitSimulationResult:
    """Run deterministic ADC, bias, power-state, and supply-drop scenarios.

    Unknown supply coupling is not treated as zero: the affected ADC result is
    explicitly unavailable while the current and supply-drop calculation remains
    available. Each device's bias and thermal-noise streams are independent.
    """
    if not isinstance(config, CircuitSimulationConfig):
        raise ValueError("config must be CircuitSimulationConfig")
    device_biases, noise_generators, profile_revisions = _prepare_device_streams(config)
    frames = tuple(
        _simulate_frame(config, sequence, device_biases, noise_generators)
        for sequence in range(config.frame_count)
    )
    return CircuitSimulationResult(
        seed=config.seed,
        model_version=_MODEL_VERSION,
        evidence_level=_EVIDENCE_LEVEL,
        profile_source_revisions=profile_revisions,
        frames=frames,
        limitations=_LIMITATIONS,
    )
