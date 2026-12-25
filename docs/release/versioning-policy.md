# Component semantic versioning policy

This policy supplements the product publication rules in docs/release/versioning.md. Product, firmware, API, and application versions describe different compatibility surfaces; they must not be collapsed into one number or silently copied between components.

## Canonical sources

| Component | Version source | Contract |
|---|---|---|
| Product and Python distribution | Root VERSION; mirrored by pyproject.toml project.version | SemVer 2.0.0; Python metadata uses the exact PEP 440 equivalent. Release tags and OCI labels continue to use the product version. |
| Firmware image | firmware/Cargo.toml package.version | SemVer 2.0.0. Every releasable package under crates/**/Cargo.toml also has an independently valid SemVer version. A firmware package version is not the product version. |
| Firmware build identity in device inventory | Existing device_registry firmware_version field | Store MAJOR.MINOR.PATCH+build.N, where N is a non-negative, monotonically increasing build number from the producing build. Preserve the full value verbatim in inventory and diagnostics. Do not substitute the firmware updater's integer anti-rollback counter for this human-readable SemVer identity. |
| API | api/versioning.py API_VERSION and API_PREFIX | The URL carries the SemVer major only: API_VERSION "1" means API SemVer 1.0.0 and canonical prefix /api/v1. Backward-compatible minor and patch changes remain within that major; an incompatible contract requires a new major prefix. |
| Dashboard | Root VERSION | The static Dashboard is shipped as part of the product container and inherits the product version. It has no independent package manifest. |
| Responder PWA | Root VERSION | The static PWA is shipped with the Dashboard and inherits the product version. Its web manifest deliberately has no second version field. |
| Worker application | apps/worker-app/pubspec.yaml version | Dart/Flutter form MAJOR.MINOR.PATCH+BUILD. The numeric build component is required and is independent of the product container version. |

Do not force firmware, API, or Worker application versions to equal the product version. A release manifest must retain the product version and exact source/artifact digest; component versions remain independently inspectable.

## Firmware version and build provenance

The firmware package's Cargo version is the SemVer release identity. Each produced firmware build additionally receives a unique numeric build number. When a device is enrolled or its firmware identity is updated, persist the combined value in the existing firmware_version field, for example 0.1.0+build.42.

The combined registry value is not a claim that the device is online, physically verified, or running the artifact now. It is declared inventory metadata. The inventory and diagnostics views display it verbatim; communication, self-test, calibration, physical acceptance, and HIL remain separate evidence states. The current firmware matrix includes simulator and compile-only profiles; this policy does not claim a production firmware binary release or physical board acceptance.

The firmware update manifest's integer firmware_version remains a monotonic anti-rollback value. It is not SemVer and must not be presented as the human-readable release/build identity.

## API deprecation policy

The API major is explicit in both API_VERSION and API_PREFIX. The legacy /v1 compatibility alias must emit all of the following while it remains available:

- Deprecation, using the configured UTC epoch;
- Sunset, using the configured HTTP date;
- Link with rel="successor-version" pointing to the canonical /api/vN route;
- X-API-Migration identifying the replacement route and method.

A deprecation window is at least 180 and at most 184 days (six calendar months, allowing for month length). The configured epoch, ISO sunset date, and HTTP sunset date must agree. Removing or changing the legacy route before its sunset requires a new reviewed API-major decision; the sunset date is not a promise of production support or regulatory approval.

## Release validation

Run the read-only component checker and its focused tests before a release candidate is merged:

    python tools/version_consistency.py check
    python3 -m unittest discover -s tests -p test_component_versioning.py -v
    python tools/release_metadata.py validate --tag v$(cat VERSION)

The checker fails closed on a missing or malformed component source, a product/Python metadata mismatch, a malformed firmware or Flutter version, an API prefix/major mismatch, an inconsistent deprecation window, or an accidental independent version in the Responder PWA manifest. The test suite also verifies that a firmware SemVer plus build number survives device registration and appears in both support-facing inventory and diagnostics.

This checker is read-only. It does not publish artifacts, enroll real devices, update a running fleet, sign firmware, or establish HIL, safety, clinical, regulatory, or production acceptance.
