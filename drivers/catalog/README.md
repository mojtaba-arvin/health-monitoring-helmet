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

The native resolver currently ships three reviewed metadata entries:

- adi.max86141.ppg@0.1.0 — raw PPG over SPI.
- bosch.bme280.environment@0.1.0 — raw temperature, pressure and humidity ADC channels over I2C (up to 3.4 MHz) or four-wire SPI mode 0/3 (up to 10 MHz).
- tdk.icm42686.imu@0.1.0 — raw six-axis IMU over I2C or SPI.

The MAX86141 and ICM-42686-P entries are pinned to source commit 31d18acc59ffd8c06dc5d198f17e54b7e9e9d566. The BME280 entry is pinned to source commit 86dfc0f88a12932e17c841ff824a2e6a9e74f8fe. All three use the repository's MPL-2.0 license and declare HOST_TESTED conformance after their exact-head host suites pass. The MAX86141 and ICM-42686-P standalone crates also pass the repository's STM32U585CI target compile checks; BME280 target compilation is not yet verified. The OCI resolver image contains the catalog metadata because it is compiled into the native resolver binary.

The BME280 implementation is forced-mode only; normal-mode cadence, standby scheduling and IIR filtering are not implemented. Samples remain raw ADC counts with calibration identity; no compensation or derived altitude/weather/physiological value is claimed.

These are not executable plugins and are not dynamically installed or activated. Host conformance does not link a driver into a complete firmware image. For BME280, interface selection is latched at power-on: I2C requires CSB held at VDDIO and a non-floating SDO strap; selecting SPI disables I2C until the next power-on reset. The BSP must never drive interface pins high while VDDIO is off. No board, pin mapping, rail sequencing, calibration, profile-specific firmware image, physical assembly, or HIL result is selected. Keep physical support UNVERIFIED and do not claim plug-and-play readiness.
