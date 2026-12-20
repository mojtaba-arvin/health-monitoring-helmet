# BME280 environmental fixtures

This package provides deterministic, software-only BME280 register fixtures for
profile-driven simulation. The profile's `temperature` and `pressure` roles
map explicitly to the BME280 driver's environmental capability. The supported
driver identity is pinned to
`bosch.bme280.environment@0.1.0`, source revision
`7aee2f756f83abc26680f6b7980fbf9e4689b3df`, and datasheet
`BST-BME280-DS001-24 Rev 1.24 (2024-02)`.

## Exact simulated subset

- Raw data registers `0xF7..0xFE`: 20-bit pressure, 20-bit temperature,
  and 16-bit humidity ADC fields.
- Synthetic calibration register images: 26-byte temperature/pressure block and
  7-byte humidity block. The fixture identity uses the same FNV-1a byte hash
  as the host driver; it is a synthetic fixture identity, not a physical
  calibration record.
- Explicit profile dispatch for `temperature` or `pressure` roles only when
  the driver ID is the pinned BME280 driver. Existing `ppg` and `imu` roles
  retain their separate raw simulators. Unsupported roles fail closed.
- Deterministic seeded register images, device-specific replay seed,
  fixture-clock step/drift, timestamp/sequence/configuration provenance, and
  explicit stale, saturated, invalid, missing, FIFO, power, bus-timeout,
  transport, and device-fault states.
- Recovery is represented by a later valid frame after a fault or reconnect;
  no persistent healthy state is inferred from absent data.

The Python `SampleMetadata` and `EnvironmentalSample` types structurally mirror
`helmet_hal::SampleMetadata` and `helmet_hal::EnvironmentalSample`. The fixture
packs and exposes raw register bytes and raw HAL-shaped counts. It
does not implement temperature/pressure/humidity compensation, conversion
formulas, environmental units, altitude, weather, thermal response, or sensor
noise models. It does not claim that a simulated register image is produced by
the physical BME280 silicon.

## Evidence boundary

Profile simulation remains `SIMULATED`, with `physical_hil_eligible=false`.
This fixture cannot upgrade target-build, physical-HIL, calibration, accuracy,
electrical compatibility, environmental safety, or scientific evidence.
