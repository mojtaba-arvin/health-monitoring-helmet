# Create and review a hardware profile

A hardware profile describes a reusable design configuration. It is not a physical device record, an assembly identity, or proof that a board works.

## Before opening the builder

Collect authoritative sources for the exact board and component revisions:

- Board and MCU part numbers, revision and errata.
- Sensor roles, datasheets, bus addresses or chip selects, pins, clocks and interrupt behavior.
- Power rails, voltage domains, current limits, sequencing and isolation.
- Driver ID, version, license and source provenance.
- Units, ranges, sample rates, timestamps, FIFO behavior, saturation and fault semantics.

Use UNSET or UNVERIFIED with a reason for unknown values. Never infer pin mappings, voltage limits, current draw, calibration values, serial numbers, or board revisions from a product name or connector shape.

## Create the draft

1. Start the local Dashboard and open http://127.0.0.1:8765/profile-builder.
2. Connect with the local Dashboard operator token. The builder keeps it in page memory; do not put it in a profile, file, URL, browser storage, Issue, or Pull Request.
3. Choose a stable lowercase profile ID. A reference candidate is only a starting point, not a supported-parts whitelist.
4. Add one device row per sensor or device. Use the role that matches its data contract; do not disguise one sensor type as another.
5. Declare buses, addresses, pins, clocks, power rails and platform capabilities. Keep required capabilities explicit.
6. Add calibration references only when immutable calibration artifacts exist. A calibration requirement is not a calibration result.
7. Save the profile. The registry creates an immutable revision 1 in DRAFT with canonical content hash and provenance.

A later change creates a new revision. Do not edit an existing revision in place.

## Validate and review

1. Export the profile JSON and review it in version control.
2. Use the declarative compatibility preview to inspect missing capabilities and unresolved fields.
3. If configured, run the separate native resolver action. If the binary is absent, record it as unavailable; do not relabel the declarative preview as native validation.
4. Run the selection check. The Dashboard requires TARGET_BUILD_VERIFIED for target-build configuration selection.
5. Keep physical status UNVERIFIED until exact-assembly evidence is accepted.

The maturity states are separate: DRAFT, SCHEMA_VALID, CAPABILITY_COMPATIBLE, DRIVER_IMPLEMENTED, HOST_CONFORMANT, TARGET_BUILD_VERIFIED, SIMULATOR_VERIFIED, and DEPRECATED. None of the software states proves electrical compatibility or physical operation.

## Import and fork

Export an existing profile, review its provenance, and import it under a new profile ID when making a fork. Import validates the bundle and creates a new DRAFT revision. It does not copy physical acceptance or instance identity.

Keep serial numbers, lot numbers and asset tags out of reusable profiles. Those belong to a separate device instance and its evidence records.

## Activation is intentionally unavailable

The local profile API exposes a deliberate unavailable response for POST /v1/profiles/{profile_id}/activate (501 Not Implemented). A profile edit, compatibility result, target build, or simulator result cannot activate hardware or flash firmware.

For the full field-level workflow and API contract, see the [hardware profile user guide](../hardware/PROFILE-USER-GUIDE.md) and [profile reference](../reference/hardware-profiles.md).