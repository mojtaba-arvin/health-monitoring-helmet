# Driver catalog contract

This directory defines a versioned, metadata-only catalog contract. A manifest is a claim about a driver release, not proof that the driver is safe, physically compatible, or production-ready.

## Resolution rules

- Every selection pins an exact driver identifier and exact semantic version.
- Catalog entries are ordered by identifier and ascending version. Duplicate identifier/version pairs are invalid.
- There is no wildcard, implicit latest-version, or fallback resolution.
- A candidate must match the requested device role, interface, profile-schema range, firmware range, toolchain range, platform capabilities, bus frequency, exact dependency pins, licensing/redistribution policy, and minimum conformance level.
- Unknown required bus frequency is not treated as compatible.
- A missing or mismatched dependency is rejected.
- The resolver returns metadata and a compatible bus identifier only. It never loads, links, executes, installs, or activates driver code or firmware.

## Manifest contents

The schema requires immutable source revision, vendor/model identity, supported roles and interfaces, platform capabilities, minimum bus frequency, profile-schema range, firmware and Rust-toolchain compatibility, SPDX licensing, firmware-blob digests and licenses, redistribution constraints, exact dependencies, conformance level, and known limitations.

The catalog schema and Rust descriptors are contracts only. An entry must not be added as supported until its source, licensing, interface conformance, and target evidence are reviewed. The UNVERIFIED and INTERFACE_CONTRACT levels do not imply target or physical verification.

## Separation from activation

Package integrity, signature verification, trust roots, allowlists, activation, rollback, and runtime isolation belong to the separate driver trust and activation work package. A valid manifest does not authorize code execution.

## Example

The following fixture is deliberately non-production and uses an example.invalid source. It exists to demonstrate the shape of an exact pin, not to advertise a supported driver.

    {
      "schema_version": 1,
      "driver_id": "example.vendor.ppg",
      "version": "1.0.0",
      "vendor": "Example Vendor",
      "model": "Example PPG",
      "source": {
        "url": "https://example.invalid/driver",
        "revision": "commit-unverified"
      },
      "device_roles": ["ppg"],
      "supported_interfaces": ["spi"],
      "required_capabilities": ["spi"],
      "minimum_bus_frequency_hz": 4000000,
      "profile_schema": { "minimum": 1, "maximum": 1 },
      "firmware_compatibility": { "minimum": "1.0.0", "maximum": "1.5.0" },
      "toolchain_compatibility": { "minimum": "1.83.0", "maximum": "1.89.0" },
      "license": { "spdx_id": "Apache-2.0" },
      "firmware_blobs": [],
      "redistribution": { "source_allowed": true, "firmware_allowed": true },
      "dependencies": [],
      "conformance_level": "INTERFACE_CONTRACT",
      "known_limitations": ["Example fixture only; not a supported production driver."]
    }


## Current built-in catalog

The native resolver currently ships six versioned metadata entries: four HOST_TESTED driver crate entries, one INTERFACE_CONTRACT driver crate, and one UNVERIFIED candidate:

- adi.max86141.ppg@0.1.0 — raw PPG over SPI.
- bosch.bme280.environment@0.1.0 — raw temperature, pressure and humidity ADC channels over I2C (up to 3.4 MHz) or four-wire SPI mode 0/3 (up to 10 MHz).
- bosch.bme680.environment@0.1.0 — raw temperature, pressure, humidity and 10-bit gas-resistance ADC channels over I2C (up to 3.4 MHz) or four-wire SPI mode 0/3 (up to 10 MHz); BME680 low-gas variant only, caller-supplied heater configuration, and complete 42-byte calibration identity.
- invensense.mpu6050.imu@0.1.0 — raw six-axis MPU-6050 IMU over I2C only; datasheet-backed ranges and 1 KiB FIFO contract.
- tdk.icm42686.imu@0.1.0 — raw six-axis IMU over I2C or SPI.
- ublox.max-m10s.gnss@0.1.0 — u-blox M10 UART/NMEA/UBX parser candidate; metadata only and UNVERIFIED pending exact module selection and conformance evidence.

The MAX86141 and ICM-42686-P entries are pinned to source commit 31d18acc59ffd8c06dc5d198f17e54b7e9e9d566. The BME280 entry is pinned to source commit 7aee2f756f83abc26680f6b7980fbf9e4689b3df. These four entries use the repository's MPL-2.0 license and declare HOST_TESTED conformance after their exact-head host suites pass. The BME680 entry is pinned to source commit b9e3646ac883dc185683a9fc02da47739054d425 and declares INTERFACE_CONTRACT until its exact-head host suite passes; it remains metadata-only and physically UNVERIFIED. The MPU-6050 driver is pinned to source commit e763c96d641f98600173c9b1e24c0d04d7bcbea2 and is HOST_TESTED after exact-head Rust/Python conformance and the pinned STM32 target crate cross-check; it remains I2C-only, metadata-only, and physically UNVERIFIED. The manufacturer marks MPU-6050 obsolete and lists ICM-42670-P as an alternate without guaranteeing interchangeability. The official product-center document list was reviewed and no separate errata document was identified; the public TDK InvenSense software organization was reviewed and no MPU-6050-specific upstream repository was identified. The project driver is independently authored; no upstream source is copied or redistributed. The u-blox M10 candidate is pinned to source commit 431444c060ecd8c96aed50f2245fe431245e2645 and remains UNVERIFIED; the exact module/order code, host-conformance evidence, target build, and physical board binding are not established. The MAX86141 and ICM-42686-P standalone crates also pass the repository's STM32U585CI target compile checks; BME280 and BME680 target compilation are not yet verified. The OCI resolver image contains the catalog metadata because it is compiled into the native resolver binary.

The BME280 and BME680 implementations are forced-mode only; normal-mode cadence, standby scheduling and IIR filtering are not implemented. BME680 samples preserve gas-valid and heater-stable flags; no BSEC, IAQ, VOC, air-quality or health inference is provided. Samples remain raw ADC counts with calibration identity; no compensation or derived altitude/weather/physiological value is claimed.

These are not executable plugins and are not dynamically installed or activated. Host conformance does not link a driver into a complete firmware image. For BME280, interface selection is latched at power-on: I2C requires CSB held at VDDIO and a non-floating SDO strap; selecting SPI disables I2C until the next power-on reset. The BSP must never drive interface pins high while VDDIO is off. No board, pin mapping, rail sequencing, calibration, profile-specific firmware image, physical assembly, or HIL result is selected. Keep physical support UNVERIFIED and do not claim plug-and-play readiness.
