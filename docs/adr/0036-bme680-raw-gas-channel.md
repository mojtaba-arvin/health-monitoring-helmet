# ADR 0036: BME680 low-gas raw register driver

- Status: Accepted
- Date: 2026-12-28
- Issue: #982

## Context

The environmental HAL already carries raw BME280 temperature, pressure, and
humidity ADC fields. The Stage 6.2 sensor catalog includes BME680, but the
generic CO/CO2 event generator is not a BME680 model. Treating that generator as
a device emulator would create a false hardware or gas-safety claim.

The BME680 exposes a low-gas variant and a distinct BME688/high-gas variant.
Its raw gas channel includes an ADC value, range code, gas-valid flag, and
heater-stable flag. Those flags must remain separate from sample-level
availability and from any health or safety interpretation.

## Decision

1. Add a project-owned `helmet-drivers-env-bme680` crate, pinned to the BME680
   low-gas identity (chip ID `0x61`, variant ID `0x00`) and reject variant
   ID `0x01`.
2. Support bounded I2C and four-wire SPI mode 0/3 register access with explicit
   address, frequency, transfer, and timeout bounds.
3. Preserve the complete 42-byte calibration image and a stable FNV-1a
   calibration identity. Keep calibration identity distinct from compensation.
4. Add an optional raw gas channel to the environmental HAL. BME280 explicitly
   supplies no gas channel; BME680 preserves raw ADC/range/flags.
5. Acquire in bounded forced mode, require explicit caller heater settings,
   and fail visibly on reset, calibration, transport, conversion, and recovery
   errors.
6. Add a deterministic software-only BME680 FIELD0 fixture. It must not
   calculate compensated values, resistance in ohms, IAQ, VOC, gas
   concentration, or health/safety status.
7. Keep target firmware, hardware activation, device-mock activation, physical
   calibration, and HIL evidence unverified and blocked.

## Consequences

- Raw environmental consumers can distinguish a missing gas channel from a
  gas channel whose sensor flags are false.
- BME280 remains source-compatible through an explicit `None` gas channel.
- BME680 host tests and simulation establish only software contract behavior.
- A later board-specific task must separately pin the module/order code,
  rails, interface straps, pin mapping, thermal conditions, calibration, and
  physical test evidence before hardware activation.

## References

- Bosch BME68x SensorAPI v4.4.8, commit
  `80ea120a8b8ac987d7d79eb68a9ed796736be845`, BSD-3-Clause (comparison only).
- Bosch Sensortec BME680 datasheet, `BST-BME680-DS001-09 Rev 1.9 (2024-02)`.
- [Official BME680 datasheet](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme680-ds001.pdf).
- [Project BME680 contract](../../contracts/sensors/bme680.md).
- [Raw sample contract](../../contracts/sensors/raw-sample-contract.md).
