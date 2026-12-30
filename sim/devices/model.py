"""Profile-derived virtual buses and devices for deterministic software simulation.

This module models declared topology and synthetic faults only. It never probes
hardware, infers electrical compatibility, or creates physical evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping
import zlib

from sim.environment import (
    BME280_DRIVER_ID,
    BME280_DRIVER_VERSION,
    BME280_SOURCE_REVISION,
    BME680_DRIVER_ID,
    BME680_DRIVER_VERSION,
    BME680_SOURCE_REVISION,
    Bme280FixtureConfig,
    Bme280FixtureFrame,
    Bme680FixtureConfig,
    Bme680FixtureFrame,
    RawGasResistance,
    SampleMetadata,
    EnvironmentalSample,
    pack_bme280_data_registers,
    pack_bme680_field0,
    simulate_bme280_fixture,
    simulate_bme680_fixture,
)
from sim.model import SimulationConfig, simulate

_ENVIRONMENTAL_EVENTS = {
    "bus_timeout",
    "conversion_timeout",
    "transport_fault",
    "device_fault",
    "stale",
    "saturated",
    "invalid_sample",
}
_DEVICE_EVENTS = {
    "remove",
    "reconnect",
    "fifo_overflow",
    *_ENVIRONMENTAL_EVENTS,
}
_PROFILE_EVENTS = {"power_loss", "power_restore"}
# The profile schema exposes environmental channels as temperature/pressure
# roles; both map explicitly to the driver's environmental capability.
_ENVIRONMENTAL_ROLES = {"temperature", "pressure"}


@dataclass(frozen=True)
class VirtualBus:
    bus_id: str
    kind: str
    frequency_hz: int | None
    optional: bool


@dataclass(frozen=True)
class VirtualDevice:
    device_id: str
    role: str
    vendor: str
    model: str
    driver_id: str
    driver_version: str
    driver_source_revision: str | None
    bus_ids: tuple[str, ...]
    capabilities: tuple[str, ...]


@dataclass(frozen=True)
class VirtualHardware:
    profile_id: str
    revision: int
    buses: tuple[VirtualBus, ...]
    devices: tuple[VirtualDevice, ...]


@dataclass(frozen=True)
class VirtualDeviceEvent:
    """One deterministic lifecycle or fault event at a frame sequence."""

    kind: str
    sequence: int
    device_id: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in _DEVICE_EVENTS | _PROFILE_EVENTS:
            raise ValueError(f"unsupported virtual-device event: {self.kind}")
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("event sequence must be a non-negative integer")
        if self.kind in _DEVICE_EVENTS:
            if not isinstance(self.device_id, str) or not self.device_id:
                raise ValueError(f"{self.kind} requires a device_id")
        elif self.device_id is not None:
            raise ValueError(f"{self.kind} is a profile-wide event and cannot name a device")


@dataclass(frozen=True)
class VirtualObservation:
    device_id: str
    role: str
    timestamp_us: int
    sequence: int
    status: str
    raw_counts: tuple[int, ...] | None
    configuration_id: int
    environmental_fixture: Bme280FixtureFrame | Bme680FixtureFrame | None = None


@dataclass(frozen=True)
class VirtualHardwareFrame:
    timestamp_us: int
    sequence: int
    power_available: bool
    observations: tuple[VirtualObservation, ...]


def _is_bme280_device(device: VirtualDevice) -> bool:
    return (
        device.role in _ENVIRONMENTAL_ROLES
        and device.driver_id == BME280_DRIVER_ID
        and device.driver_version == BME280_DRIVER_VERSION
        and device.driver_source_revision == BME280_SOURCE_REVISION
        and device.vendor.lower() == "bosch"
        and device.model.upper() == "BME280"
    )


def _is_bme680_device(device: VirtualDevice) -> bool:
    return (
        device.role in _ENVIRONMENTAL_ROLES
        and device.driver_id == BME680_DRIVER_ID
        and device.driver_version == BME680_DRIVER_VERSION
        and device.driver_source_revision == BME680_SOURCE_REVISION
        and device.vendor.lower() == "bosch"
        and device.model.upper() == "BME680"
    )


def _validate_profile_header(profile: Mapping[str, Any]) -> tuple[str, int, list, list]:
    if not isinstance(profile, Mapping):
        raise ValueError("profile must be a mapping")
    if type(profile.get("schema_version")) is not int or profile["schema_version"] != 1:
        raise ValueError("only hardware profile schema version 1 is supported")
    profile_id, revision = profile.get("profile_id"), profile.get("revision")
    if not isinstance(profile_id, str) or not profile_id:
        raise ValueError("profile_id must be a non-empty string")
    if type(revision) is not int or revision < 1:
        raise ValueError("revision must be a positive integer")
    raw_buses, raw_devices = profile.get("bus_topology"), profile.get("devices")
    if not isinstance(raw_buses, list) or not isinstance(raw_devices, list):
        raise ValueError("profile must declare bus_topology and devices arrays")
    return profile_id, revision, raw_buses, raw_devices


def _parse_virtual_bus(item: Any, bus_ids: set[str]) -> tuple[VirtualBus, str]:
    if not isinstance(item, Mapping):
        raise ValueError("each bus descriptor must be an object")
    bus_id, kind = item.get("bus_id"), item.get("kind")
    frequency, optional = item.get("frequency_hz"), item.get("optional")
    if not isinstance(bus_id, str) or not bus_id or bus_id in bus_ids:
        raise ValueError("bus identifiers must be unique non-empty strings")
    if not isinstance(kind, str) or not kind:
        raise ValueError(f"bus {bus_id} has no interface kind")
    if frequency is not None and (type(frequency) is not int or frequency <= 0):
        raise ValueError(f"bus {bus_id} has an invalid declared frequency")
    if type(optional) is not bool:
        raise ValueError(f"bus {bus_id} must declare optional as a boolean")
    return VirtualBus(bus_id, kind, frequency, optional), kind


def _build_virtual_buses(raw_buses: list) -> tuple[list[VirtualBus], set[str], dict[str, str]]:
    buses: list[VirtualBus] = []
    bus_ids: set[str] = set()
    bus_kinds: dict[str, str] = {}
    for item in raw_buses:
        bus, kind = _parse_virtual_bus(item, bus_ids)
        bus_ids.add(bus.bus_id)
        bus_kinds[bus.bus_id] = kind
        buses.append(bus)
    return buses, bus_ids, bus_kinds


def _device_driver_metadata(
    item: Mapping[str, Any],
) -> tuple[str | None, str | None, str | None]:
    driver = item.get("driver")
    driver_id = driver.get("id") if isinstance(driver, Mapping) else None
    driver_version = driver.get("version") if isinstance(driver, Mapping) else None
    driver_source = driver.get("source") if isinstance(driver, Mapping) else None
    provenance = item.get("provenance", {})
    sources = provenance.get("sources", []) if isinstance(provenance, Mapping) else []
    revision = next((
        source.get("revision") for source in sources
        if isinstance(source, Mapping) and source.get("uri") == driver_source
    ), None)
    return driver_id, driver_version, revision


def _device_bus_assignment(
    device_id: str, role: str, driver_id: str, interface: Any,
    bus_ids: set[str], bus_kinds: dict[str, str],
) -> str | None:
    if not isinstance(interface, Mapping):
        raise ValueError(f"device {device_id} has an invalid interface descriptor")
    bus_id = interface.get("bus_id")
    if bus_id is None:
        return None
    if not isinstance(bus_id, str) or bus_id not in bus_ids:
        raise ValueError(f"device {device_id} references an undeclared bus")
    if role in _ENVIRONMENTAL_ROLES and driver_id in {BME280_DRIVER_ID, BME680_DRIVER_ID}:
        interface_kind = interface.get("kind")
        if interface_kind not in {"i2c", "spi"} or bus_kinds[bus_id] != interface_kind:
            raise ValueError(
                "environmental driver interface kind must match an explicit I2C or SPI bus"
            )
    return bus_id


def _assigned_device_buses(
    device_id: str, role: str, driver_id: str, interfaces: list,
    bus_ids: set[str], bus_kinds: dict[str, str],
) -> tuple[str, ...]:
    assigned: list[str] = []
    for interface in interfaces:
        bus_id = _device_bus_assignment(
            device_id, role, driver_id, interface, bus_ids, bus_kinds
        )
        if bus_id is not None and bus_id not in assigned:
            assigned.append(bus_id)
    return tuple(assigned)


def _validate_device_identity(item: Any) -> tuple[str, str, str, str]:
    if not isinstance(item, Mapping):
        raise ValueError("each device descriptor must be an object")
    device_id, role = item.get("device_id"), item.get("role")
    vendor, model = item.get("vendor"), item.get("model")
    if not isinstance(device_id, str) or not device_id:
        raise ValueError("device identifiers must be non-empty strings")
    if not isinstance(role, str) or not role:
        raise ValueError(f"device {device_id} has no role")
    if (
        not isinstance(vendor, str)
        or not vendor
        or not isinstance(model, str)
        or not model
    ):
        raise ValueError(f"device {device_id} must declare vendor and model")
    return device_id, role, vendor, model


def _validate_device_driver(
    item: Mapping[str, Any], device_id: str
) -> tuple[str, str, str | None]:
    driver_id, driver_version, source_revision = _device_driver_metadata(item)
    if not isinstance(driver_id, str) or not driver_id:
        raise ValueError(f"device {device_id} must declare a driver ID")
    if not isinstance(driver_version, str) or not driver_version:
        raise ValueError(f"device {device_id} must declare a driver version")
    return driver_id, driver_version, source_revision


def _validate_device_capabilities(
    item: Mapping[str, Any], device_id: str
) -> tuple[list, tuple[str, ...]]:
    interfaces, capabilities = item.get("interfaces"), item.get("capabilities")
    if not isinstance(interfaces, list) or not isinstance(capabilities, list):
        raise ValueError(f"device {device_id} must declare interfaces and capabilities arrays")
    if any(not isinstance(value, str) or not value for value in capabilities):
        raise ValueError(f"device {device_id} has an invalid capability")
    return interfaces, tuple(capabilities)


def _build_virtual_device(
    item: Mapping[str, Any], bus_ids: set[str], bus_kinds: dict[str, str]
) -> VirtualDevice:
    device_id, role, vendor, model = _validate_device_identity(item)
    driver_id, driver_version, source_revision = _validate_device_driver(item, device_id)
    interfaces, capabilities = _validate_device_capabilities(item, device_id)
    assigned_buses = _assigned_device_buses(
        device_id, role, driver_id, interfaces, bus_ids, bus_kinds
    )
    return VirtualDevice(
        device_id=device_id, role=role, vendor=vendor, model=model,
        driver_id=driver_id, driver_version=driver_version,
        driver_source_revision=source_revision, bus_ids=assigned_buses,
        capabilities=capabilities,
    )


def _build_virtual_devices(
    raw_devices: list, bus_ids: set[str], bus_kinds: dict[str, str]
) -> tuple[VirtualDevice, ...]:
    devices: list[VirtualDevice] = []
    device_ids: set[str] = set()
    for item in raw_devices:
        device = _build_virtual_device(item, bus_ids, bus_kinds)
        if device.device_id in device_ids:
            raise ValueError("device identifiers must be unique non-empty strings")
        device_ids.add(device.device_id)
        devices.append(device)
    return tuple(devices)


def build_virtual_hardware(profile: Mapping[str, Any]) -> VirtualHardware:
    """Build a bounded virtual topology from a schema-validated profile mapping."""
    profile_id, revision, raw_buses, raw_devices = _validate_profile_header(profile)
    buses, bus_ids, bus_kinds = _build_virtual_buses(raw_buses)
    devices = _build_virtual_devices(raw_devices, bus_ids, bus_kinds)
    return VirtualHardware(profile_id, revision, tuple(buses), devices)


def _with_environmental_status(
    fixture: Bme280FixtureFrame | Bme680FixtureFrame,
    *,
    timestamp_us: int,
    status: str,
    sample: EnvironmentalSample | None,
    raw_registers: bytes | None = None,
) -> Bme280FixtureFrame | Bme680FixtureFrame:
    metadata = SampleMetadata(
        timestamp_us=timestamp_us, sequence=fixture.metadata.sequence, status=status,
    )
    if sample is not None:
        sample = replace(sample, metadata=metadata)
    return replace(
        fixture, metadata=metadata, sample=sample,
        raw_registers=fixture.raw_registers if raw_registers is None else raw_registers,
    )


def _validate_simulation_inputs(
    hardware: VirtualHardware, clock_drift_ppm: int,
    environmental_fixture: Bme280FixtureConfig | None,
    bme680_fixture: Bme680FixtureConfig | None,
) -> tuple[Bme280FixtureConfig, Bme680FixtureConfig]:
    if not isinstance(hardware, VirtualHardware):
        raise ValueError("hardware must be VirtualHardware")
    if type(clock_drift_ppm) is not int or not -100_000 <= clock_drift_ppm <= 100_000:
        raise ValueError("clock_drift_ppm must be an integer between -100000 and 100000")
    environmental_fixture = environmental_fixture or Bme280FixtureConfig()
    bme680_fixture = bme680_fixture or Bme680FixtureConfig()
    if not isinstance(environmental_fixture, Bme280FixtureConfig):
        raise ValueError("environmental_fixture must be Bme280FixtureConfig")
    if not isinstance(bme680_fixture, Bme680FixtureConfig):
        raise ValueError("bme680_fixture must be Bme680FixtureConfig")
    return environmental_fixture, bme680_fixture


def _validate_supported_topology(
    hardware: VirtualHardware,
) -> tuple[dict[str, VirtualDevice], dict[str, VirtualBus]]:
    devices_by_id = {device.device_id: device for device in hardware.devices}
    buses_by_id = {bus.bus_id: bus for bus in hardware.buses}
    for device in hardware.devices:
        if device.role in {"ppg", "imu"}:
            continue
        if not (_is_bme280_device(device) or _is_bme680_device(device)):
            raise ValueError(
                f"unsupported virtual-device role/driver combination: {device.role}/{device.driver_id}"
            )
        if not device.bus_ids or any(
            buses_by_id[bus_id].kind not in {"i2c", "spi"} for bus_id in device.bus_ids
        ):
            raise ValueError("BME280/BME680 virtual devices require an explicit I2C or SPI bus")
    return devices_by_id, buses_by_id


def _validate_event(
    event: VirtualDeviceEvent, frame_count: int, known_ids: set[str],
    devices_by_id: dict[str, VirtualDevice],
) -> None:
    if not isinstance(event, VirtualDeviceEvent):
        raise ValueError("events must contain VirtualDeviceEvent values")
    if event.sequence >= frame_count:
        raise ValueError("event sequence is outside the configured simulation")
    if event.device_id is not None and event.device_id not in known_ids:
        raise ValueError(f"event references unknown device: {event.device_id}")
    if event.kind in _ENVIRONMENTAL_EVENTS:
        target = devices_by_id[event.device_id]
        if not (_is_bme280_device(target) or _is_bme680_device(target)):
            raise ValueError(
                f"{event.kind} is supported only for a source-pinned BME280/BME680 device"
            )


def _group_validated_events(
    events: tuple[VirtualDeviceEvent, ...], frame_count: int,
    devices_by_id: dict[str, VirtualDevice],
) -> dict[int, list[VirtualDeviceEvent]]:
    known_ids = set(devices_by_id)
    seen_events: set[tuple[str, int, str | None]] = set()
    seen_device_sequence: set[tuple[str, int]] = set()
    grouped: dict[int, list[VirtualDeviceEvent]] = {}
    for event in events:
        _validate_event(event, frame_count, known_ids, devices_by_id)
        key = (event.kind, event.sequence, event.device_id)
        if key in seen_events:
            raise ValueError(f"duplicate virtual-device event: {key}")
        seen_events.add(key)
        if event.device_id is not None:
            device_key = (event.device_id, event.sequence)
            if device_key in seen_device_sequence:
                raise ValueError(f"conflicting device events at sequence {device_key}")
            seen_device_sequence.add(device_key)
        grouped.setdefault(event.sequence, []).append(event)
    return grouped


def _build_device_traces(
    hardware: VirtualHardware, base_config: SimulationConfig, frame_count: int,
    timestamp_step_us: int, configuration_id: int, clock_drift_ppm: int,
    environmental_fixture: Bme280FixtureConfig, bme680_fixture: Bme680FixtureConfig,
) -> tuple[dict[str, tuple[Any, ...]], dict[str, tuple[Bme280FixtureFrame | Bme680FixtureFrame, ...]]]:
    traces: dict[str, tuple[Any, ...]] = {}
    environmental: dict[str, tuple[Bme280FixtureFrame | Bme680FixtureFrame, ...]] = {}
    for device in hardware.devices:
        device_seed = (base_config.seed + zlib.crc32(device.device_id.encode("utf-8"))) & 0xFFFFFFFFFFFFFFFF
        if device.role in {"ppg", "imu"}:
            traces[device.device_id] = simulate(SimulationConfig(
                seed=device_seed, frame_count=frame_count,
                timestamp_step_us=timestamp_step_us, configuration_id=configuration_id,
            ))
        elif _is_bme280_device(device):
            environmental[device.device_id] = simulate_bme280_fixture(
                seed=device_seed, frame_count=frame_count, timestamp_step_us=timestamp_step_us,
                configuration_id=configuration_id, clock_drift_ppm=clock_drift_ppm,
                fixture=environmental_fixture,
            )
        else:
            environmental[device.device_id] = simulate_bme680_fixture(
                seed=device_seed, frame_count=frame_count, timestamp_step_us=timestamp_step_us,
                configuration_id=configuration_id, clock_drift_ppm=clock_drift_ppm,
                fixture=bme680_fixture,
            )
    return traces, environmental


def _apply_sequence_events(
    events: tuple[VirtualDeviceEvent, ...], present: dict[str, bool],
    power_available: bool,
) -> tuple[bool, set[str], dict[str, str]]:
    overflowed: set[str] = set()
    device_faults: dict[str, str] = {}
    for event in events:
        if event.kind == "remove":
            present[event.device_id] = False
        elif event.kind == "reconnect":
            present[event.device_id] = True
        elif event.kind == "fifo_overflow":
            overflowed.add(event.device_id)
        elif event.kind == "power_loss":
            power_available = False
        elif event.kind == "power_restore":
            power_available = True
        elif event.device_id is not None:
            device_faults[event.device_id] = event.kind
    return power_available, overflowed, device_faults


def _saturated_environmental_fixture(
    fixture: Bme280FixtureFrame | Bme680FixtureFrame, timestamp_us: int,
) -> Bme280FixtureFrame | Bme680FixtureFrame:
    sample = fixture.sample
    if sample is None:
        raise ValueError("saturated environmental fixture requires a raw sample")
    if isinstance(fixture, Bme680FixtureFrame):
        gas = RawGasResistance(1023, 15, True, True)
        sample = replace(
            sample, raw_temperature=0x000F_FFFF, raw_pressure=0x000F_FFFF,
            raw_humidity=0xFFFF, raw_gas_resistance=gas,
        )
        registers = pack_bme680_field0(
            0x000F_FFFF, 0x000F_FFFF, 0xFFFF,
            gas.adc, gas.range, gas.gas_valid, gas.heater_stable,
        )
    else:
        sample = replace(
            sample, raw_temperature=0x000F_FFFF, raw_pressure=0x000F_FFFF,
            raw_humidity=0xFFFF, raw_gas_resistance=None,
        )
        registers = pack_bme280_data_registers(0x000F_FFFF, 0x000F_FFFF, 0xFFFF)
    return _with_environmental_status(
        fixture, timestamp_us=timestamp_us, status="saturated",
        sample=sample, raw_registers=registers,
    )


def _invalid_environmental_fixture(
    fixture: Bme280FixtureFrame | Bme680FixtureFrame, timestamp_us: int,
) -> Bme280FixtureFrame | Bme680FixtureFrame:
    sample = fixture.sample
    if sample is None:
        raise ValueError("invalid environmental fixture requires a raw sample")
    sample = replace(
        sample, metadata=replace(sample.metadata, status="invalid"),
        raw_temperature=0x0008_0000, raw_pressure=0x0008_0000, raw_humidity=0x8000,
    )
    if isinstance(fixture, Bme680FixtureFrame):
        gas = RawGasResistance(0, 0, False, False)
        sample = replace(sample, raw_gas_resistance=gas)
        registers = pack_bme680_field0(
            0x0008_0000, 0x0008_0000, 0x8000,
            gas.adc, gas.range, gas.gas_valid, gas.heater_stable,
        )
    else:
        sample = replace(sample, raw_gas_resistance=None)
        registers = pack_bme280_data_registers(0x0008_0000, 0x0008_0000, 0x8000)
    return _with_environmental_status(
        fixture, timestamp_us=timestamp_us, status="invalid",
        sample=sample, raw_registers=registers,
    )


def _environmental_fault_frame(
    fixture: Bme280FixtureFrame | Bme680FixtureFrame, fault: str | None,
    timestamp_us: int,
) -> tuple[str, Bme280FixtureFrame | Bme680FixtureFrame]:
    if fault in {"bus_timeout", "conversion_timeout", "transport_fault"}:
        return "transport_fault", _with_environmental_status(
            fixture, timestamp_us=timestamp_us, status="transport_fault", sample=None,
        )
    if fault == "device_fault":
        return "device_fault", _with_environmental_status(
            fixture, timestamp_us=timestamp_us, status="device_fault", sample=None,
        )
    if fault == "stale":
        return "stale", _with_environmental_status(
            fixture, timestamp_us=timestamp_us, status="stale", sample=fixture.sample,
        )
    if fault == "saturated":
        return "saturated", _saturated_environmental_fixture(fixture, timestamp_us)
    if fault == "invalid_sample":
        return "invalid", _invalid_environmental_fixture(fixture, timestamp_us)
    if fixture.metadata.timestamp_us != timestamp_us:
        fixture = _with_environmental_status(
            fixture, timestamp_us=timestamp_us, status="valid", sample=fixture.sample,
        )
    return "valid", fixture


def _apply_availability_status(
    status: str, counts: tuple[int, ...] | None,
    environmental: Bme280FixtureFrame | Bme680FixtureFrame | None,
    timestamp_us: int, power_available: bool, is_present: bool, overflowed: bool,
) -> tuple[str, tuple[int, ...] | None, Bme280FixtureFrame | Bme680FixtureFrame | None]:
    if not power_available:
        status = "power_fault"
    elif not is_present:
        status = "missing"
    elif overflowed:
        status = "fifo_overrun"
    else:
        return status, counts, environmental
    if environmental is not None:
        environmental = _with_environmental_status(
            environmental, timestamp_us=timestamp_us, status=status, sample=None,
        )
    return status, None, environmental


def _observe_virtual_device(
    device: VirtualDevice, sequence: int, timestamp_us: int, configuration_id: int,
    traces: dict[str, tuple[Any, ...]],
    environmental_traces: dict[str, tuple[Bme280FixtureFrame | Bme680FixtureFrame, ...]],
    device_faults: dict[str, str], power_available: bool, present: dict[str, bool],
    overflowed: set[str],
) -> VirtualObservation:
    counts: tuple[int, ...] | None = None
    environmental: Bme280FixtureFrame | Bme680FixtureFrame | None = None
    status = "valid"
    if device.role in {"ppg", "imu"}:
        raw = traces[device.device_id][sequence]
        sample = raw.optical if device.role == "ppg" else raw.imu
        counts = sample.raw_counts
    else:
        environmental = environmental_traces[device.device_id][sequence]
        status, environmental = _environmental_fault_frame(
            environmental, device_faults.get(device.device_id), timestamp_us,
        )
    status, counts, environmental = _apply_availability_status(
        status, counts, environmental, timestamp_us, power_available,
        present[device.device_id], device.device_id in overflowed,
    )
    return VirtualObservation(
        device_id=device.device_id, role=device.role, timestamp_us=timestamp_us,
        sequence=sequence, status=status, raw_counts=counts,
        configuration_id=configuration_id, environmental_fixture=environmental,
    )


def simulate_virtual_hardware(
    hardware: VirtualHardware,
    *,
    seed: int,
    frame_count: int,
    timestamp_step_us: int,
    configuration_id: int = 0,
    clock_drift_ppm: int = 0,
    events: tuple[VirtualDeviceEvent, ...] = (),
    environmental_fixture: Bme280FixtureConfig | None = None,
    bme680_fixture: Bme680FixtureConfig | None = None,
) -> tuple[VirtualHardwareFrame, ...]:
    """Generate typed PPG/IMU traces and source-pinned BME280/BME680 fixtures."""
    environmental_fixture, bme680_fixture = _validate_simulation_inputs(
        hardware, clock_drift_ppm, environmental_fixture, bme680_fixture,
    )
    base_config = SimulationConfig(
        seed=seed, frame_count=frame_count,
        timestamp_step_us=timestamp_step_us, configuration_id=configuration_id,
    )
    devices_by_id, _ = _validate_supported_topology(hardware)
    events_by_sequence = _group_validated_events(events, frame_count, devices_by_id)
    traces, environmental_traces = _build_device_traces(
        hardware, base_config, frame_count, timestamp_step_us, configuration_id,
        clock_drift_ppm, environmental_fixture, bme680_fixture,
    )
    present = {device.device_id: True for device in hardware.devices}
    power_available = True
    frames: list[VirtualHardwareFrame] = []
    for sequence in range(frame_count):
        power_available, overflowed, device_faults = _apply_sequence_events(
            tuple(events_by_sequence.get(sequence, ())), present, power_available,
        )
        timestamp_us = sequence * timestamp_step_us
        timestamp_us += (timestamp_us * clock_drift_ppm) // 1_000_000
        observations = tuple(
            _observe_virtual_device(
                device, sequence, timestamp_us, configuration_id, traces,
                environmental_traces, device_faults, power_available, present, overflowed,
            )
            for device in hardware.devices
        )
        frames.append(VirtualHardwareFrame(
            timestamp_us=timestamp_us, sequence=sequence,
            power_available=power_available, observations=observations,
        ))
    return tuple(frames)
