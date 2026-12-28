"""Deterministic BME280 and BME680 raw-register fixtures for software-only simulation.

The fixture emits datasheet-layout register bytes and raw HAL values. It does
not compensate ADC counts or model physical environmental behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass

_MASK64 = 0xFFFFFFFFFFFFFFFF
_NONZERO_SEED = 0x9E3779B97F4A7C15
_MULTIPLIER = 0x2545F4914F6CDD1D
_RAW20_MAX = 0x000F_FFFF
_RAW16_MAX = 0xFFFF
_RAW20_INVALID = 0x0008_0000
_RAW16_INVALID = 0x8000

BME280_DRIVER_ID = "bosch.bme280.environment"
BME280_DRIVER_VERSION = "0.1.0"
BME280_SOURCE_REVISION = "7aee2f756f83abc26680f6b7980fbf9e4689b3df"
BME280_DATASHEET_REVISION = "BST-BME280-DS001-24 Rev 1.24 (2024-02)"
BME680_DRIVER_ID = "bosch.bme680.environment"
BME680_DRIVER_VERSION = "0.1.0"
BME680_SOURCE_REVISION = "b9e3646ac883dc185683a9fc02da47739054d425"
BME680_DATASHEET_REVISION = "BST-BME680-DS001-09 Rev 1.9 (2024-02)"

# Synthetic calibration bytes shared with the host driver's fake-register
# fixture. They are test bytes, not a physical sensor calibration record.
_DEFAULT_CALIBRATION_FIRST = bytes([
    0x70, 0x6B, 0x00, 0x00, 0x00, 0x00, 0x7D, 0x8E,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x4B,
])
_DEFAULT_CALIBRATION_HUMIDITY = bytes([0x6A, 0x01, 0x00, 0x14, 0x2E, 0x03, 0x1E])


@dataclass(frozen=True)
class SampleMetadata:
    """Python structural mirror of `helmet_hal::SampleMetadata`."""
    timestamp_us: int
    sequence: int
    status: str

    def __post_init__(self) -> None:
        if type(self.timestamp_us) is not int or not 0 <= self.timestamp_us <= _MASK64:
            raise ValueError("timestamp_us must be an unsigned 64-bit integer")
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("sequence must be a non-negative integer")
        if self.status not in {
            "valid", "missing", "stale", "saturated", "invalid",
            "transport_fault", "device_fault", "fifo_overrun", "power_fault",
        }:
            raise ValueError(f"unsupported environmental sample status: {self.status}")


@dataclass(frozen=True)
class RawGasResistance:
    """Raw BME680 gas ADC count, range code, and sensor-owned validity flags."""

    adc: int
    range: int
    gas_valid: bool
    heater_stable: bool

    def __post_init__(self) -> None:
        if type(self.adc) is not int or not 0 <= self.adc <= 1023:
            raise ValueError("gas ADC must fit the BME680 10-bit field")
        if type(self.range) is not int or not 0 <= self.range <= 15:
            raise ValueError("gas range must fit the BME680 4-bit field")
        if type(self.gas_valid) is not bool or type(self.heater_stable) is not bool:
            raise ValueError("gas validity and heater stability must be booleans")

    def is_well_formed(self) -> bool:
        return 0 <= self.adc <= 1023 and 0 <= self.range <= 15

    def is_valid_and_stable(self) -> bool:
        return self.gas_valid and self.heater_stable


@dataclass(frozen=True)
class EnvironmentalSample:
    """Raw `helmet_hal::EnvironmentalSample` mirror; ADC counts remain uncompensated."""

    metadata: SampleMetadata
    raw_temperature: int | None
    raw_pressure: int | None
    raw_humidity: int | None
    raw_gas_resistance: RawGasResistance | None
    calibration_id: int
    configuration_id: int

    def __post_init__(self) -> None:
        if not isinstance(self.metadata, SampleMetadata):
            raise ValueError("metadata must be SampleMetadata")
        if self.raw_temperature is not None and (
            type(self.raw_temperature) is not int or not 0 <= self.raw_temperature <= _RAW20_MAX
        ):
            raise ValueError("raw_temperature must fit the BME280 20-bit ADC field")
        if self.raw_pressure is not None and (
            type(self.raw_pressure) is not int or not 0 <= self.raw_pressure <= _RAW20_MAX
        ):
            raise ValueError("raw_pressure must fit the BME280 20-bit ADC field")
        if self.raw_humidity is not None and (
            type(self.raw_humidity) is not int or not 0 <= self.raw_humidity <= _RAW16_MAX
        ):
            raise ValueError("raw_humidity must fit the BME280 16-bit ADC field")
        if self.raw_gas_resistance is not None and (
            not isinstance(self.raw_gas_resistance, RawGasResistance)
            or not self.raw_gas_resistance.is_well_formed()
        ):
            raise ValueError("raw_gas_resistance must be a well-formed RawGasResistance")
        if (
            self.raw_temperature is None
            and self.raw_pressure is None
            and self.raw_humidity is None
            and self.raw_gas_resistance is None
        ):
            raise ValueError("at least one raw environmental channel must be present")
        if self.metadata.status == "valid" and (
            self.raw_temperature == _RAW20_INVALID
            or self.raw_pressure == _RAW20_INVALID
            or self.raw_humidity == _RAW16_INVALID
        ):
            raise ValueError("valid BME280 samples cannot contain invalid ADC sentinels")
        if type(self.calibration_id) is not int or not 0 <= self.calibration_id <= 0xFFFFFFFF:
            raise ValueError("calibration_id must be an unsigned 32-bit integer")
        if type(self.configuration_id) is not int or not 0 <= self.configuration_id <= 0xFFFFFFFF:
            raise ValueError("configuration_id must be an unsigned 32-bit integer")


@dataclass(frozen=True)
class Bme280FixtureConfig:
    """Version-pinned synthetic register/calibration image."""

    calibration_first: bytes = _DEFAULT_CALIBRATION_FIRST
    calibration_humidity: bytes = _DEFAULT_CALIBRATION_HUMIDITY

    def __post_init__(self) -> None:
        if not isinstance(self.calibration_first, bytes) or len(self.calibration_first) != 26:
            raise ValueError("BME280 first calibration block must contain exactly 26 bytes")
        if not isinstance(self.calibration_humidity, bytes) or len(self.calibration_humidity) != 7:
            raise ValueError("BME280 humidity calibration block must contain exactly 7 bytes")
        if int.from_bytes(self.calibration_first[0:2], "little") == 0:
            raise ValueError("synthetic BME280 T1 calibration coefficient cannot be zero")
        if int.from_bytes(self.calibration_first[6:8], "little") == 0:
            raise ValueError("synthetic BME280 P1 calibration coefficient cannot be zero")

    @property
    def calibration_id(self) -> int:
        """Match the driver's FNV-1a identity over the exact calibration bytes."""
        value = 0x811C9DC5
        for byte in self.calibration_first + self.calibration_humidity:
            value ^= byte
            value = (value * 0x01000193) & 0xFFFFFFFF
        return value


@dataclass(frozen=True)
class Bme280FixtureFrame:
    metadata: SampleMetadata
    sample: EnvironmentalSample | None
    raw_registers: bytes
    calibration_first: bytes
    calibration_humidity: bytes
    seed: int
    timestamp_step_us: int
    configuration_id: int
    clock_drift_ppm: int = 0
    driver_id: str = BME280_DRIVER_ID
    driver_version: str = BME280_DRIVER_VERSION
    source_revision: str = BME280_SOURCE_REVISION
    datasheet_revision: str = BME280_DATASHEET_REVISION

    def __post_init__(self) -> None:
        if not isinstance(self.metadata, SampleMetadata):
            raise ValueError("metadata must be SampleMetadata")
        if not isinstance(self.raw_registers, bytes) or len(self.raw_registers) != 8:
            raise ValueError("BME280 data register image must contain exactly 8 bytes")
        if not isinstance(self.calibration_first, bytes) or len(self.calibration_first) != 26:
            raise ValueError("BME280 calibration image must contain exactly 26 first-block bytes")
        if not isinstance(self.calibration_humidity, bytes) or len(self.calibration_humidity) != 7:
            raise ValueError("BME280 calibration image must contain exactly 7 humidity-block bytes")
        if type(self.seed) is not int or not 0 <= self.seed <= _MASK64:
            raise ValueError("fixture seed must be an unsigned 64-bit integer")
        if type(self.timestamp_step_us) is not int or self.timestamp_step_us <= 0:
            raise ValueError("fixture timestamp_step_us must be positive")
        if type(self.configuration_id) is not int or not 0 <= self.configuration_id <= 0xFFFFFFFF:
            raise ValueError("fixture configuration_id must be an unsigned 32-bit integer")
        if type(self.clock_drift_ppm) is not int or not -100_000 <= self.clock_drift_ppm <= 100_000:
            raise ValueError("fixture clock_drift_ppm must be between -100000 and 100000")
        expected_timestamp = self.metadata.sequence * self.timestamp_step_us
        expected_timestamp += (expected_timestamp * self.clock_drift_ppm) // 1_000_000
        if self.metadata.timestamp_us != expected_timestamp:
            raise ValueError("fixture timestamp does not match its clock provenance")
        unavailable_statuses = {
            "missing", "transport_fault", "device_fault", "fifo_overrun", "power_fault"
        }
        if self.sample is None and self.metadata.status not in unavailable_statuses:
            raise ValueError("a valid or sample-level fault frame must retain its raw sample")
        if self.sample is not None and self.metadata.status in unavailable_statuses:
            raise ValueError("an unavailable frame cannot retain an environmental sample")
        if self.sample is not None and self.sample.metadata != self.metadata:
            raise ValueError("fixture and sample metadata must match")
        if self.sample is not None and self.sample.configuration_id != self.configuration_id:
            raise ValueError("fixture and sample configuration IDs must match")
        if self.sample is not None:
            decoded_temperature, decoded_pressure, decoded_humidity = _unpack_data_registers(
                self.raw_registers
            )
            if (
                self.sample.raw_temperature is not None
                and self.sample.raw_temperature != decoded_temperature
            ):
                raise ValueError("raw temperature sample does not match the register image")
            if (
                self.sample.raw_pressure is not None
                and self.sample.raw_pressure != decoded_pressure
            ):
                raise ValueError("raw pressure sample does not match the register image")
            if (
                self.sample.raw_humidity is not None
                and self.sample.raw_humidity != decoded_humidity
            ):
                raise ValueError("raw humidity sample does not match the register image")
        if self.driver_id != BME280_DRIVER_ID or self.driver_version != BME280_DRIVER_VERSION:
            raise ValueError("fixture driver identity must match the pinned BME280 driver")
        if self.source_revision != BME280_SOURCE_REVISION:
            raise ValueError("fixture source revision must match the pinned BME280 driver")
        if self.datasheet_revision != BME280_DATASHEET_REVISION:
            raise ValueError("fixture datasheet revision must match the pinned BME280 source")


class _XorShift64Star:
    """Fixed fixture PRNG independent of Python's random-module version."""

    def __init__(self, seed: int) -> None:
        self._state = seed if seed != 0 else _NONZERO_SEED

    def next_u64(self) -> int:
        value = self._state
        value ^= value >> 12
        value ^= (value << 25) & _MASK64
        value ^= value >> 27
        self._state = value & _MASK64
        return (self._state * _MULTIPLIER) & _MASK64


def _raw_value(value: int, maximum: int, invalid_sentinel: int) -> int:
    result = value & maximum
    return (result + 1) & maximum if result == invalid_sentinel else result


def pack_bme280_data_registers(pressure: int, temperature: int, humidity: int) -> bytes:
    """Pack registers 0xF7..0xFE using the BME280 datasheet bit layout."""
    if type(pressure) is not int or not 0 <= pressure <= _RAW20_MAX:
        raise ValueError("pressure must fit the BME280 20-bit ADC field")
    if type(temperature) is not int or not 0 <= temperature <= _RAW20_MAX:
        raise ValueError("temperature must fit the BME280 20-bit ADC field")
    if type(humidity) is not int or not 0 <= humidity <= _RAW16_MAX:
        raise ValueError("humidity must fit the BME280 16-bit ADC field")
    return bytes([
        (pressure >> 12) & 0xFF,
        (pressure >> 4) & 0xFF,
        (pressure & 0x0F) << 4,
        (temperature >> 12) & 0xFF,
        (temperature >> 4) & 0xFF,
        (temperature & 0x0F) << 4,
        (humidity >> 8) & 0xFF,
        humidity & 0xFF,
    ])


def _unpack_data_registers(registers: bytes) -> tuple[int, int, int]:
    if len(registers) != 8:
        raise ValueError("BME280 data register image must contain exactly 8 bytes")
    pressure = ((registers[0] << 12) | (registers[1] << 4) | (registers[2] >> 4)) & _RAW20_MAX
    temperature = ((registers[3] << 12) | (registers[4] << 4) | (registers[5] >> 4)) & _RAW20_MAX
    humidity = (registers[6] << 8) | registers[7]
    return temperature, pressure, humidity


def simulate_bme280_fixture(
    *,
    seed: int,
    frame_count: int,
    timestamp_step_us: int,
    configuration_id: int = 0,
    clock_drift_ppm: int = 0,
    fixture: Bme280FixtureConfig | None = None,
) -> tuple[Bme280FixtureFrame, ...]:
    """Generate seeded raw BME280 register images and HAL-shaped samples."""
    if type(seed) is not int or not 0 <= seed <= _MASK64:
        raise ValueError("seed must be an unsigned 64-bit integer")
    if type(frame_count) is not int or not 1 <= frame_count <= 4096:
        raise ValueError("frame_count must be between 1 and 4096")
    if type(timestamp_step_us) is not int or timestamp_step_us <= 0:
        raise ValueError("timestamp_step_us must be an explicit positive integer")
    if (frame_count - 1) * timestamp_step_us > _MASK64:
        raise ValueError("fixture timestamps exceed the unsigned 64-bit range")
    if type(configuration_id) is not int or not 0 <= configuration_id <= 0xFFFFFFFF:
        raise ValueError("configuration_id must be an unsigned 32-bit integer")
    if type(clock_drift_ppm) is not int or not -100_000 <= clock_drift_ppm <= 100_000:
        raise ValueError("clock_drift_ppm must be between -100000 and 100000")
    fixture = fixture or Bme280FixtureConfig()
    if not isinstance(fixture, Bme280FixtureConfig):
        raise ValueError("fixture must be Bme280FixtureConfig")

    generator = _XorShift64Star(seed)
    frames: list[Bme280FixtureFrame] = []
    for sequence in range(frame_count):
        pressure = _raw_value(generator.next_u64(), _RAW20_MAX, _RAW20_INVALID)
        temperature = _raw_value(generator.next_u64(), _RAW20_MAX, _RAW20_INVALID)
        humidity = _raw_value(generator.next_u64(), _RAW16_MAX, _RAW16_INVALID)
        registers = pack_bme280_data_registers(pressure, temperature, humidity)
        raw_temperature, raw_pressure, raw_humidity = _unpack_data_registers(registers)
        timestamp_us = sequence * timestamp_step_us
        timestamp_us += (timestamp_us * clock_drift_ppm) // 1_000_000
        if timestamp_us > _MASK64:
            raise ValueError("fixture timestamp exceeds the unsigned 64-bit range")
        metadata = SampleMetadata(
            timestamp_us=timestamp_us,
            sequence=sequence,
            status="valid",
        )
        sample = EnvironmentalSample(
            metadata=metadata,
            raw_temperature=raw_temperature,
            raw_pressure=raw_pressure,
            raw_humidity=raw_humidity,
            raw_gas_resistance=None,
            calibration_id=fixture.calibration_id,
            configuration_id=configuration_id,
        )
        frames.append(Bme280FixtureFrame(
            metadata=metadata,
            sample=sample,
            raw_registers=registers,
            calibration_first=fixture.calibration_first,
            calibration_humidity=fixture.calibration_humidity,
            seed=seed,
            timestamp_step_us=timestamp_step_us,
            configuration_id=configuration_id,
            clock_drift_ppm=clock_drift_ppm,
        ))
    return tuple(frames)


def _default_bme680_calibration() -> bytes:
    raw = bytearray((index * 3 + 1) & 0xFF for index in range(42))
    raw[31], raw[32] = 0x00, 0x64
    raw[4], raw[5] = 0x00, 0x40
    raw[33], raw[34] = 0xE8, 0x03
    raw[35], raw[36], raw[37], raw[39] = 2, 1, 1, 0x20
    return bytes(raw)


_DEFAULT_BME680_CALIBRATION = _default_bme680_calibration()


@dataclass(frozen=True)
class Bme680FixtureConfig:
    """Version-pinned synthetic BME680 calibration and raw gas flag settings."""

    calibration_bytes: bytes = _DEFAULT_BME680_CALIBRATION
    gas_valid: bool = True
    heater_stable: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.calibration_bytes, bytes) or len(self.calibration_bytes) != 42:
            raise ValueError("BME680 calibration image must contain exactly 42 bytes")
        if all(value == 0 for value in self.calibration_bytes) or all(
            value == 0xFF for value in self.calibration_bytes
        ):
            raise ValueError("BME680 synthetic calibration image cannot be empty or erased")
        if int.from_bytes(self.calibration_bytes[31:33], "little") == 0:
            raise ValueError("BME680 synthetic T1 calibration coefficient cannot be zero")
        if int.from_bytes(self.calibration_bytes[4:6], "little") == 0:
            raise ValueError("BME680 synthetic P1 calibration coefficient cannot be zero")
        if type(self.gas_valid) is not bool or type(self.heater_stable) is not bool:
            raise ValueError("BME680 gas flags must be booleans")

    @property
    def calibration_id(self) -> int:
        """Match the Rust driver's FNV-1a identity over all 42 calibration bytes."""
        value = 0x811C9DC5
        for byte in self.calibration_bytes:
            value ^= byte
            value = (value * 0x01000193) & 0xFFFFFFFF
        return value


@dataclass(frozen=True)
class Bme680FixtureFrame:
    """Synthetic BME680 field-0 register image and raw HAL-shaped observation."""

    metadata: SampleMetadata
    sample: EnvironmentalSample | None
    raw_registers: bytes
    calibration_bytes: bytes
    seed: int
    timestamp_step_us: int
    configuration_id: int
    clock_drift_ppm: int = 0
    driver_id: str = BME680_DRIVER_ID
    driver_version: str = BME680_DRIVER_VERSION
    source_revision: str = BME680_SOURCE_REVISION
    datasheet_revision: str = BME680_DATASHEET_REVISION

    def __post_init__(self) -> None:
        if not isinstance(self.metadata, SampleMetadata):
            raise ValueError("metadata must be SampleMetadata")
        if not isinstance(self.raw_registers, bytes) or len(self.raw_registers) != 17:
            raise ValueError("BME680 field-0 register image must contain exactly 17 bytes")
        if not isinstance(self.calibration_bytes, bytes) or len(self.calibration_bytes) != 42:
            raise ValueError("BME680 calibration image must contain exactly 42 bytes")
        if type(self.seed) is not int or not 0 <= self.seed <= _MASK64:
            raise ValueError("fixture seed must be an unsigned 64-bit integer")
        if type(self.timestamp_step_us) is not int or self.timestamp_step_us <= 0:
            raise ValueError("fixture timestamp_step_us must be positive")
        if type(self.configuration_id) is not int or not 0 <= self.configuration_id <= 0xFFFFFFFF:
            raise ValueError("fixture configuration_id must be an unsigned 32-bit integer")
        if type(self.clock_drift_ppm) is not int or not -100_000 <= self.clock_drift_ppm <= 100_000:
            raise ValueError("fixture clock_drift_ppm must be between -100000 and 100000")
        expected_timestamp = self.metadata.sequence * self.timestamp_step_us
        expected_timestamp += (expected_timestamp * self.clock_drift_ppm) // 1_000_000
        if self.metadata.timestamp_us != expected_timestamp:
            raise ValueError("fixture timestamp does not match its clock provenance")
        Bme680FixtureConfig(calibration_bytes=self.calibration_bytes)
        unavailable_statuses = {
            "missing", "transport_fault", "device_fault", "fifo_overrun", "power_fault"
        }
        if self.sample is None and self.metadata.status not in unavailable_statuses:
            raise ValueError("a valid or sample-level fault frame must retain its raw sample")
        if self.sample is not None and self.metadata.status in unavailable_statuses:
            raise ValueError("an unavailable frame cannot retain an environmental sample")
        if self.sample is not None:
            if self.sample.metadata != self.metadata:
                raise ValueError("fixture and sample metadata must match")
            if self.sample.configuration_id != self.configuration_id:
                raise ValueError("fixture and sample configuration IDs must match")
            if self.sample.calibration_id != Bme680FixtureConfig(
                calibration_bytes=self.calibration_bytes
            ).calibration_id:
                raise ValueError("fixture and sample calibration identities must match")
            temperature, pressure, humidity, gas = unpack_bme680_field0(self.raw_registers)
            if (
                self.sample.raw_temperature != temperature
                or self.sample.raw_pressure != pressure
                or self.sample.raw_humidity != humidity
                or self.sample.raw_gas_resistance != gas
            ):
                raise ValueError("BME680 sample does not match the field-0 register image")
        if self.driver_id != BME680_DRIVER_ID or self.driver_version != BME680_DRIVER_VERSION:
            raise ValueError("fixture driver identity must match the pinned BME680 driver")
        if self.source_revision != BME680_SOURCE_REVISION:
            raise ValueError("fixture source revision must match the pinned BME680 driver")
        if self.datasheet_revision != BME680_DATASHEET_REVISION:
            raise ValueError("fixture datasheet revision must match the pinned BME680 source")


def pack_bme680_field0(
    pressure: int,
    temperature: int,
    humidity: int,
    gas_adc: int,
    gas_range: int,
    gas_valid: bool,
    heater_stable: bool,
    *,
    status: int = 0x80,
) -> bytes:
    """Pack the BME680 17-byte FIELD0 block using the low-gas variant layout."""
    if type(pressure) is not int or not 0 <= pressure <= _RAW20_MAX:
        raise ValueError("pressure must fit the BME680 20-bit ADC field")
    if type(temperature) is not int or not 0 <= temperature <= _RAW20_MAX:
        raise ValueError("temperature must fit the BME680 20-bit ADC field")
    if type(humidity) is not int or not 0 <= humidity <= _RAW16_MAX:
        raise ValueError("humidity must fit the BME680 16-bit ADC field")
    if type(gas_adc) is not int or not 0 <= gas_adc <= 1023:
        raise ValueError("gas ADC must fit the BME680 10-bit field")
    if type(gas_range) is not int or not 0 <= gas_range <= 15:
        raise ValueError("gas range must fit the BME680 4-bit field")
    if type(gas_valid) is not bool or type(heater_stable) is not bool:
        raise ValueError("gas validity and heater stability must be booleans")
    if type(status) is not int or not 0 <= status <= 0xFF:
        raise ValueError("field status must fit one byte")
    gas_lsb = ((gas_adc & 0x03) << 6) | (0x20 if gas_valid else 0)
    gas_lsb |= 0x10 if heater_stable else 0
    gas_lsb |= gas_range
    return bytes([
        status, 0,
        (pressure >> 12) & 0xFF, (pressure >> 4) & 0xFF, (pressure & 0x0F) << 4,
        (temperature >> 12) & 0xFF, (temperature >> 4) & 0xFF, (temperature & 0x0F) << 4,
        (humidity >> 8) & 0xFF, humidity & 0xFF,
        0, 0, 0,
        (gas_adc >> 2) & 0xFF, gas_lsb,
        0, 0,
    ])


def unpack_bme680_field0(registers: bytes) -> tuple[int, int, int, RawGasResistance]:
    """Decode raw channels and gas flags from a BME680 low-gas FIELD0 image."""
    if not isinstance(registers, bytes) or len(registers) != 17:
        raise ValueError("BME680 field-0 register image must contain exactly 17 bytes")
    pressure = ((registers[2] << 12) | (registers[3] << 4) | (registers[4] >> 4)) & _RAW20_MAX
    temperature = ((registers[5] << 12) | (registers[6] << 4) | (registers[7] >> 4)) & _RAW20_MAX
    humidity = (registers[8] << 8) | registers[9]
    gas = RawGasResistance(
        adc=(registers[13] << 2) | (registers[14] >> 6),
        range=registers[14] & 0x0F,
        gas_valid=bool(registers[14] & 0x20),
        heater_stable=bool(registers[14] & 0x10),
    )
    return temperature, pressure, humidity, gas


def simulate_bme680_fixture(
    *,
    seed: int,
    frame_count: int,
    timestamp_step_us: int,
    configuration_id: int = 0,
    clock_drift_ppm: int = 0,
    fixture: Bme680FixtureConfig | None = None,
) -> tuple[Bme680FixtureFrame, ...]:
    """Generate seeded raw BME680 field-0 images; no compensation or air-quality model."""
    if type(seed) is not int or not 0 <= seed <= _MASK64:
        raise ValueError("seed must be an unsigned 64-bit integer")
    if type(frame_count) is not int or not 1 <= frame_count <= 4096:
        raise ValueError("frame_count must be between 1 and 4096")
    if type(timestamp_step_us) is not int or timestamp_step_us <= 0:
        raise ValueError("timestamp_step_us must be an explicit positive integer")
    if (frame_count - 1) * timestamp_step_us > _MASK64:
        raise ValueError("fixture timestamps exceed the unsigned 64-bit range")
    if type(configuration_id) is not int or not 0 <= configuration_id <= 0xFFFFFFFF:
        raise ValueError("configuration_id must be an unsigned 32-bit integer")
    if type(clock_drift_ppm) is not int or not -100_000 <= clock_drift_ppm <= 100_000:
        raise ValueError("clock_drift_ppm must be between -100000 and 100000")
    fixture = fixture or Bme680FixtureConfig()
    if not isinstance(fixture, Bme680FixtureConfig):
        raise ValueError("fixture must be Bme680FixtureConfig")

    generator = _XorShift64Star(seed)
    frames: list[Bme680FixtureFrame] = []
    for sequence in range(frame_count):
        pressure = _raw_value(generator.next_u64(), _RAW20_MAX, _RAW20_INVALID)
        temperature = _raw_value(generator.next_u64(), _RAW20_MAX, _RAW20_INVALID)
        humidity = _raw_value(generator.next_u64(), _RAW16_MAX, _RAW16_INVALID)
        gas_adc = generator.next_u64() & 0x03FF
        gas_range = generator.next_u64() & 0x0F
        registers = pack_bme680_field0(
            pressure,
            temperature,
            humidity,
            gas_adc,
            gas_range,
            fixture.gas_valid,
            fixture.heater_stable,
        )
        raw_temperature, raw_pressure, raw_humidity, raw_gas = unpack_bme680_field0(registers)
        timestamp_us = sequence * timestamp_step_us
        timestamp_us += (timestamp_us * clock_drift_ppm) // 1_000_000
        if timestamp_us > _MASK64:
            raise ValueError("fixture timestamp exceeds the unsigned 64-bit range")
        metadata = SampleMetadata(timestamp_us=timestamp_us, sequence=sequence, status="valid")
        sample = EnvironmentalSample(
            metadata=metadata,
            raw_temperature=raw_temperature,
            raw_pressure=raw_pressure,
            raw_humidity=raw_humidity,
            raw_gas_resistance=raw_gas,
            calibration_id=fixture.calibration_id,
            configuration_id=configuration_id,
        )
        frames.append(Bme680FixtureFrame(
            metadata=metadata,
            sample=sample,
            raw_registers=registers,
            calibration_bytes=fixture.calibration_bytes,
            seed=seed,
            timestamp_step_us=timestamp_step_us,
            configuration_id=configuration_id,
            clock_drift_ppm=clock_drift_ppm,
        ))
    return tuple(frames)
