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
