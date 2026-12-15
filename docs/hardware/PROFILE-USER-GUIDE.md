# Hardware profile user guide

## Purpose and current boundary

A hardware profile is a versioned description of a *design configuration*: board, processor, BSP, device roles, buses, pins, clocks, power rails, capabilities, firmware constraints and references to calibration artifacts. It is not a record of one physical assembly.

The Dashboard profile builder is available at `/profile-builder` when the local Dashboard server is configured with a ProfileRegistry and operator token. It creates immutable `DRAFT` revisions. It does not discover attached hardware, install or execute drivers, activate a device, prove electrical safety, or establish physical support.

Use the builder for metadata and software configuration preparation. Do not enter patient data, personal identifiers, credentials, raw physiological samples or clinical measurements.

## Before creating a profile

1. Identify the intended product use and the required sensor/device roles.
2. Collect the official datasheet, exact revision and errata for each component.
3. Record board/MCU/BSP identity, interfaces, address or chip-select, pin mapping, clock limits, power rails, sequencing, voltage domains and isolation requirements.
4. Record measurement units, raw range, sample-rate range, timestamp semantics, FIFO/interrupt behavior, saturation and fault semantics.
5. Identify the exact driver ID/version and license. A driver reference in a profile is metadata; it does not authorize loading code.
6. Mark every unknown as `UNSET` or `UNVERIFIED` with a reason. Never guess a voltage, pin, revision, current, calibration value or serial number.

## Create a profile in the Dashboard

1. Start the repository's local Gateway/Dashboard using the documented project deployment procedure. Open `/profile-builder` on the same origin as the Dashboard.
2. Connect with the local operator token. The builder keeps the token in page memory and clears it when the page is left. Do not put it in a profile, file, URL, browser storage or issue.
3. Enter a stable lowercase profile ID. Choose the reference candidate only if it is useful as a starting point; otherwise select a custom board/MCU. Reference candidates are not a supported-parts whitelist.
4. Add one device row per sensor or other device. Use the role that matches its data contract. Use a new role contract for genuinely different semantics; do not disguise a pressure or temperature sensor as PPG/IMU.
5. Declare each bus, pin, clock and power rail. Ensure the device interface and profile topology agree. Record voltage and current from authoritative component and board sources, not from connector shape or marketing claims.
6. Declare available, required and optional platform capabilities. A required capability missing from the profile must remain a compatibility error.
7. Add calibration references only when real immutable artifacts exist. A requirement for calibration is not a calibration result.
8. Add unresolved fields with explicit reasons. Preview the declarative profile and inspect the complete JSON.
9. Save. The registry creates an immutable revision 1 in `DRAFT`, with canonical content hash and provenance. Subsequent changes create a new revision; do not edit an old revision in place.

## Import, export and review

The builder supports JSON import and export. Export a saved profile, review it in version control, and import it under a new profile ID when creating a fork. Imports are validated by the registry and become a new `DRAFT`; they do not inherit physical acceptance.

The local compatibility preview is explicitly declarative. It reports declared capability gaps, unresolved fields and unverified driver metadata. It is not the native resolver and is not electrical or physical evidence.

The native compatibility action is a separate call to the configured native resolver. If the binary is absent or unavailable, the UI must report that state; it must not relabel the declarative preview as native validation. A compatible native result is still software-level capability analysis, not HIL.

## Profile maturity and what each state means

| State | Meaning | Does not prove |
|---|---|---|
| `DRAFT` | Editable candidate awaiting validation | Schema validity or compatibility |
| `SCHEMA_VALID` | Canonical profile schema accepted | Driver availability or electrical compatibility |
| `CAPABILITY_COMPATIBLE` | Declared requirements resolve against known capabilities | Electrical review or physical operation |
| `DRIVER_IMPLEMENTED` | Required driver implementation exists | Host conformance or target build |
| `HOST_CONFORMANT` | Host-fake contract suite passes | Target build or physical support |
| `TARGET_BUILD_VERIFIED` | Exact profile/firmware combination builds for its declared target | HIL or physical support |
| `SIMULATOR_VERIFIED` | Deterministic simulation passes for the declared subset | Real-device behavior |
| `DEPRECATED` | Do not use for new configurations | Automatic migration to a replacement |

The Dashboard selection check requires `TARGET_BUILD_VERIFIED`. It only reports eligibility for target-build configuration selection. It explicitly reports physical support as `NOT_ESTABLISHED`. The Dashboard activation endpoint is intentionally not implemented and returns `501 Not Implemented`; it does not flash firmware or turn on hardware.

## Profile, instance and evidence are separate

- **Profile:** reusable design description, with no board serial number or assembly identity.
- **Instance:** one observed physical assembly, with its own board/sensor serials, lot and asset identity.
- **Evidence:** one procedure/run bound to the exact profile revision and exact instance, with instruments, firmware, driver versions, artifacts, claims, limitations and review state.

Never place serial numbers, lot numbers or asset tags in a reusable profile. Never set physical status from a profile edit. A physical acceptance record is specific to the tested assembly and profile revision.

## Local API contract

The builder uses same-origin authenticated routes:

- `GET /v1/profiles` — list non-deprecated profiles.
- `POST /v1/profiles` — create a new `DRAFT` revision 1.
- `GET /v1/profiles/{profile_id}` — read the current revision.
- `GET /v1/profiles/{profile_id}/export` — export a profile bundle.
- `POST /v1/profiles/import` — import a bundle as a new `DRAFT`.
- `GET /v1/profiles/{profile_id}/compatibility-preview` — declarative preview.
- `POST /v1/profiles/{profile_id}/native-compatibility` — invoke the configured native resolver, if available.
- `POST /v1/profiles/{profile_id}/selection-check` — check the target-build selection threshold.
- `POST /v1/profiles/{profile_id}/activate` — deliberately unavailable; never activates hardware.

These routes require the configured local operator authorization and same-origin use. They are not a public multi-tenant API.

## Validation commands

From the repository root, install the pinned trace/test dependencies and run the profile schema tests:

```sh
python3 -m pip install -r requirements-trace.txt
python3 -m unittest discover -s tests -p 'test_hardware_profile_schema.py' -v
python3 -m unittest discover -s tests -p 'test_hardware_integration_docs.py' -v
```

The schema test validates the canonical profile, device, instance and physical-evidence schemas. The integration-doc test validates the committed synthetic example against the canonical schema. Importing through the Dashboard also invokes the registry's canonical validator.

## Current limitations

The current builder is a local operator workflow, not public self-service onboarding. It does not provide account creation, remote organizations, fleet-wide RBAC, automatic bus discovery, plug-and-play detection, dynamic executable driver installation, firmware flashing, calibration acquisition or remote physical commissioning. Those capabilities require separate implementation and acceptance.