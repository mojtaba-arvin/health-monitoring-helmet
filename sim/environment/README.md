# Raw environmental fixtures

This package provides deterministic, software-only raw-register fixtures for
profile-driven BME280 and BME680 simulation. It mirrors the environmental HAL
shape without adding compensated values or physical-device claims.

## BME280

The profile's temperature and pressure roles map explicitly to
`bosch.bme280.environment@0.1.0`, source revision
`7aee2f756f83abc26680f6b7980fbf9e4689b3df`, and datasheet
`BST-BME280-DS001-24 Rev 1.24 (2024-02)`.

- Raw data registers `0xF7..0xFE`: 20-bit pressure, 20-bit temperature,
  and 16-bit humidity ADC fields.
- Synthetic calibration images: 26-byte temperature/pressure block and
  7-byte humidity block.
- The BME280 sample explicitly has no gas channel.

## BME680

The BME680 fixture is pinned to
`bosch.bme680.environment@0.1.0`, source revision
`b9e3646ac883dc185683a9fc02da47739054d425`, and datasheet
`BST-BME680-DS001-09 Rev 1.9 (2024-02)`.

- Only chip ID `0x61` and low-gas variant ID `0x00` are represented.
  BME688/high-gas variant ID `0x01` is deliberately unsupported.
- The 17-byte FIELD0 image preserves 20-bit pressure and temperature,
  16-bit humidity, 10-bit gas ADC, 4-bit gas range, and the independent
  gas-valid and heater-stable flags.
- The 42-byte calibration image is synthetic and version-pinned. Its FNV-1a
  identity matches the Rust driver; it is not a physical sensor calibration.
- Gas flags remain channel-local. A sample can contain valid temperature,
  pressure, and humidity while gas_valid or heater_stable is false.
- The fixture does not calculate compensated values, gas resistance in ohms,
  IAQ, VOC, or health/safety interpretations.

## Shared simulator contract

The Python SampleMetadata, EnvironmentalSample, and RawGasResistance types
structurally mirror the corresponding Rust HAL types. Fixtures preserve seeded
register bytes, sequence/timestamp/configuration provenance, and explicit
stale, saturated, invalid, missing, FIFO, power, bus-timeout, transport, and
device-fault states. Recovery is represented by a later valid frame; absent
data is never replayed as a healthy sample.

Profile simulation remains SIMULATED with physical_hil_eligible=false.
Neither fixture upgrades target-build, physical-HIL, calibration, accuracy,
electrical compatibility, environmental safety, or scientific evidence.
