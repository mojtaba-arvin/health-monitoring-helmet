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
def _require_int(value: object, minimum: int, maximum: int, message: str) -> None:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(message)


def _require_bool(value: object, message: str) -> None:
    if type(value) is not bool:
        raise ValueError(message)


def _require_bytes(value: object, length: int, message: str) -> None:
    if not isinstance(value, bytes) or len(value) != length:
        raise ValueError(message)


def _require_optional_raw_channel(value: int | None, maximum: int, name: str, field: str) -> None:
    if value is not None and (type(value) is not int or not 0 <= value <= maximum):
        raise ValueError(f"{name} must fit the {field} ADC field")


def _has_invalid_environmental_sentinel(
    temperature: int | None, pressure: int | None, humidity: int | None
) -> bool:
    return (
        temperature == _RAW20_INVALID
        or pressure == _RAW20_INVALID
        or humidity == _RAW16_INVALID
    )


def _validate_environmental_sample(sample: EnvironmentalSample) -> None:
    if not isinstance(sample.metadata, SampleMetadata):
        raise ValueError("metadata must be SampleMetadata")
    _require_optional_raw_channel(sample.raw_temperature, _RAW20_MAX, "raw_temperature", "BME280 20-bit")
    _require_optional_raw_channel(sample.raw_pressure, _RAW20_MAX, "raw_pressure", "BME280 20-bit")
    _require_optional_raw_channel(sample.raw_humidity, _RAW16_MAX, "raw_humidity", "BME280 16-bit")
    if sample.raw_gas_resistance is not None and (
        not isinstance(sample.raw_gas_resistance, RawGasResistance)
        or not sample.raw_gas_resistance.is_well_formed()
    ):
        raise ValueError("raw_gas_resistance must be a well-formed RawGasResistance")
    if all(value is None for value in (
        sample.raw_temperature, sample.raw_pressure, sample.raw_humidity, sample.raw_gas_resistance
    )):
        raise ValueError("at least one raw environmental channel must be present")
    if sample.metadata.status == "valid" and _has_invalid_environmental_sentinel(
        sample.raw_temperature, sample.raw_pressure, sample.raw_humidity
    ):
        raise ValueError("valid environmental samples cannot contain invalid ADC sentinels")
    _require_int(sample.calibration_id, 0, 0xFFFFFFFF, "calibration_id must be an unsigned 32-bit integer")
    _require_int(sample.configuration_id, 0, 0xFFFFFFFF, "configuration_id must be an unsigned 32-bit integer")


def _validate_fixture_identity_values(
    seed: int, timestamp_step_us: int, configuration_id: int, clock_drift_ppm: int
) -> None:
    _require_int(seed, 0, _MASK64, "fixture seed must be an unsigned 64-bit integer")
    if type(timestamp_step_us) is not int or timestamp_step_us <= 0:
        raise ValueError("fixture timestamp_step_us must be positive")
    _require_int(configuration_id, 0, 0xFFFFFFFF, "configuration_id must be an unsigned 32-bit integer")
    _require_int(clock_drift_ppm, -100_000, 100_000, "clock_drift_ppm must be between -100000 and 100000")


def _validate_fixture_generation_values(
    seed: int, frame_count: int, timestamp_step_us: int, configuration_id: int, clock_drift_ppm: int
) -> None:
    _validate_fixture_identity_values(seed, timestamp_step_us, configuration_id, clock_drift_ppm)
    _require_int(frame_count, 1, 4096, "frame_count must be between 1 and 4096")
    if (frame_count - 1) * timestamp_step_us > _MASK64:
        raise ValueError("fixture timestamps exceed the unsigned 64-bit range")


def _timestamp_for_sequence(sequence: int, timestamp_step_us: int, clock_drift_ppm: int) -> int:
    timestamp_us = sequence * timestamp_step_us
    timestamp_us += (timestamp_us * clock_drift_ppm) // 1_000_000
    _require_int(timestamp_us, 0, _MASK64, "fixture timestamp exceeds the unsigned 64-bit range")
    return timestamp_us


def _validate_sample_availability(sample: EnvironmentalSample | None, status: str) -> None:
    unavailable = {"missing", "transport_fault", "device_fault", "fifo_overrun", "power_fault"}
    if sample is None and status not in unavailable:
        raise ValueError("a valid or sample-level fault frame must retain its raw sample")
    if sample is not None and status in unavailable:
        raise ValueError("an unavailable frame cannot retain an environmental sample")


def _validate_sample_identity(
    sample: EnvironmentalSample | None, metadata: SampleMetadata, configuration_id: int,
    calibration_id: int | None = None,
) -> None:
    if sample is None:
        return
    if sample.metadata != metadata:
        raise ValueError("fixture and sample metadata must match")
    if sample.configuration_id != configuration_id:
        raise ValueError("fixture and sample configuration IDs must match")
    if calibration_id is not None and sample.calibration_id != calibration_id:
        raise ValueError("fixture and sample calibration identities must match")


def _validate_fixture_common(
    metadata: SampleMetadata, raw_registers: bytes, register_length: int, seed: int,
    timestamp_step_us: int, configuration_id: int, clock_drift_ppm: int,
    sample: EnvironmentalSample | None,
) -> None:
    if not isinstance(metadata, SampleMetadata):
        raise ValueError("metadata must be SampleMetadata")
    _require_bytes(raw_registers, register_length, "environmental register image has an invalid length")
    _validate_fixture_identity_values(seed, timestamp_step_us, configuration_id, clock_drift_ppm)
    if metadata.timestamp_us != _timestamp_for_sequence(
        metadata.sequence, timestamp_step_us, clock_drift_ppm
    ):
        raise ValueError("fixture timestamp does not match its clock provenance")
    _validate_sample_availability(sample, metadata.status)
    _validate_sample_identity(sample, metadata, configuration_id)


def _validate_raw_sample(
    sample: EnvironmentalSample, temperature: int, pressure: int, humidity: int,
    gas: RawGasResistance | None = None, *, require_all_channels: bool = False,
    check_gas: bool = False,
) -> None:
    if (require_all_channels or sample.raw_temperature is not None) and sample.raw_temperature != temperature:
        raise ValueError("raw temperature sample does not match the register image")
    if (require_all_channels or sample.raw_pressure is not None) and sample.raw_pressure != pressure:
        raise ValueError("raw pressure sample does not match the register image")
    if (require_all_channels or sample.raw_humidity is not None) and sample.raw_humidity != humidity:
        raise ValueError("raw humidity sample does not match the register image")
    if check_gas and sample.raw_gas_resistance != gas:
        raise ValueError("raw gas sample does not match the register image")


def _validate_driver_provenance(
    driver_id: str, driver_version: str, source_revision: str, datasheet_revision: str,
    expected_id: str, expected_version: str, expected_source: str, expected_datasheet: str,
) -> None:
    if driver_id != expected_id or driver_version != expected_version:
        raise ValueError("fixture driver identity must match the pinned sensor driver")
    if source_revision != expected_source:
        raise ValueError("fixture source revision must match the pinned sensor driver")
    if datasheet_revision != expected_datasheet:
        raise ValueError("fixture datasheet revision must match the pinned sensor source")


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
        _validate_environmental_sample(self)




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
        _validate_fixture_common(
            self.metadata, self.raw_registers, 8, self.seed, self.timestamp_step_us,
            self.configuration_id, self.clock_drift_ppm, self.sample,
        )
        _require_bytes(self.calibration_first, 26, "BME280 first calibration block must contain exactly 26 bytes")
        _require_bytes(self.calibration_humidity, 7, "BME280 humidity calibration block must contain exactly 7 bytes")
        if self.sample is not None:
            _validate_raw_sample(self.sample, *_unpack_data_registers(self.raw_registers))
        _validate_driver_provenance(
            self.driver_id, self.driver_version, self.source_revision, self.datasheet_revision,
            BME280_DRIVER_ID, BME280_DRIVER_VERSION, BME280_SOURCE_REVISION, BME280_DATASHEET_REVISION,
        )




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
    _validate_fixture_generation_values(seed, frame_count, timestamp_step_us, configuration_id, clock_drift_ppm)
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
        metadata = SampleMetadata(
            timestamp_us=_timestamp_for_sequence(sequence, timestamp_step_us, clock_drift_ppm),
            sequence=sequence, status="valid",
        )
        sample = EnvironmentalSample(
            metadata=metadata, raw_temperature=raw_temperature, raw_pressure=raw_pressure,
            raw_humidity=raw_humidity, raw_gas_resistance=None,
            calibration_id=fixture.calibration_id, configuration_id=configuration_id,
        )
        frames.append(Bme280FixtureFrame(
            metadata=metadata, sample=sample, raw_registers=registers,
            calibration_first=fixture.calibration_first, calibration_humidity=fixture.calibration_humidity,
            seed=seed, timestamp_step_us=timestamp_step_us,
            configuration_id=configuration_id, clock_drift_ppm=clock_drift_ppm,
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
        _validate_fixture_common(
            self.metadata, self.raw_registers, 17, self.seed, self.timestamp_step_us,
            self.configuration_id, self.clock_drift_ppm, self.sample,
        )
        _require_bytes(self.calibration_bytes, 42, "BME680 calibration image must contain exactly 42 bytes")
        calibration = Bme680FixtureConfig(calibration_bytes=self.calibration_bytes)
        _validate_sample_identity(self.sample, self.metadata, self.configuration_id, calibration.calibration_id)
        if self.sample is not None:
            _validate_raw_sample(
                self.sample, *unpack_bme680_field0(self.raw_registers),
                require_all_channels=True, check_gas=True,
            )
        _validate_driver_provenance(
            self.driver_id, self.driver_version, self.source_revision, self.datasheet_revision,
            BME680_DRIVER_ID, BME680_DRIVER_VERSION, BME680_SOURCE_REVISION, BME680_DATASHEET_REVISION,
        )




def pack_bme680_field0(
    pressure: int, temperature: int, humidity: int, gas_adc: int, gas_range: int,
    gas_valid: bool, heater_stable: bool, *, status: int = 0x80,
) -> bytes:
    """Pack the BME680 17-byte FIELD0 block using the low-gas variant layout."""
    _require_int(pressure, 0, _RAW20_MAX, "pressure must fit the BME680 20-bit ADC field")
    _require_int(temperature, 0, _RAW20_MAX, "temperature must fit the BME680 20-bit ADC field")
    _require_int(humidity, 0, _RAW16_MAX, "humidity must fit the BME680 16-bit ADC field")
    _require_int(gas_adc, 0, 1023, "gas ADC must fit the BME680 10-bit field")
    _require_int(gas_range, 0, 15, "gas range must fit the BME680 4-bit field")
    _require_int(status, 0, 0xFF, "field status must fit one byte")
    _require_bool(gas_valid, "gas validity and heater stability must be booleans")
    _require_bool(heater_stable, "gas validity and heater stability must be booleans")
    gas_lsb = ((gas_adc & 0x03) << 6) | (0x20 if gas_valid else 0)
    gas_lsb |= 0x10 if heater_stable else 0
    gas_lsb |= gas_range
    return bytes([
        status, 0,
        (pressure >> 12) & 0xFF, (pressure >> 4) & 0xFF, (pressure & 0x0F) << 4,
        (temperature >> 12) & 0xFF, (temperature >> 4) & 0xFF, (temperature & 0x0F) << 4,
        (humidity >> 8) & 0xFF, humidity & 0xFF,
        0, 0, 0, (gas_adc >> 2) & 0xFF, gas_lsb, 0, 0,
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
    _validate_fixture_generation_values(seed, frame_count, timestamp_step_us, configuration_id, clock_drift_ppm)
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
            pressure, temperature, humidity, gas_adc, gas_range,
            fixture.gas_valid, fixture.heater_stable,
        )
        raw_temperature, raw_pressure, raw_humidity, raw_gas = unpack_bme680_field0(registers)
        metadata = SampleMetadata(
            timestamp_us=_timestamp_for_sequence(sequence, timestamp_step_us, clock_drift_ppm),
            sequence=sequence, status="valid",
        )
        sample = EnvironmentalSample(
            metadata=metadata, raw_temperature=raw_temperature, raw_pressure=raw_pressure,
            raw_humidity=raw_humidity, raw_gas_resistance=raw_gas,
            calibration_id=fixture.calibration_id, configuration_id=configuration_id,
        )
        frames.append(Bme680FixtureFrame(
            metadata=metadata, sample=sample, raw_registers=registers,
            calibration_bytes=fixture.calibration_bytes, seed=seed,
            timestamp_step_us=timestamp_step_us, configuration_id=configuration_id,
            clock_drift_ppm=clock_drift_ppm,
        ))
    return tuple(frames)


__all__ = [
    "BME280_DATASHEET_REVISION", "BME280_DRIVER_ID", "BME280_DRIVER_VERSION", "BME280_SOURCE_REVISION",
    "BME680_DATASHEET_REVISION", "BME680_DRIVER_ID", "BME680_DRIVER_VERSION", "BME680_SOURCE_REVISION",
    "Bme280FixtureConfig", "Bme280FixtureFrame", "Bme680FixtureConfig", "Bme680FixtureFrame",
    "EnvironmentalSample", "RawGasResistance", "SampleMetadata",
    "pack_bme280_data_registers", "pack_bme680_field0",
    "simulate_bme280_fixture", "simulate_bme680_fixture", "unpack_bme680_field0",
]
