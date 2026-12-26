# Machine-readable schemas

Schemas define payload shape and validation boundaries. Passing a schema does not establish that a component is installed, compatible with a physical assembly, calibrated, or accepted.

## Hardware and device records

| Schema | Purpose |
|---|---|
| schemas/hardware-profile.schema.json | Reusable declarative hardware design profile |
| schemas/profile-catalog.schema.json | Versioned profile catalog |
| schemas/device-descriptor.schema.json | Device/component descriptor metadata |
| schemas/device-identity.schema.json | Pseudonymous device identity |
| schemas/hardware-instance.schema.json | One observed physical assembly |
| schemas/physical-evidence.schema.json | Procedure-bound physical/HIL evidence record |
| schemas/assembly-interface.schema.json | Assembly interface and connection metadata |
| schemas/calibration-record.schema.json | Calibration artifact metadata |
| schemas/driver-manifest.schema.json | Driver provenance and compatibility metadata |
| schemas/firmware-update-manifest.schema.json | Firmware update and anti-rollback manifest |

## API contracts

- schemas/api/central-openapi-3.1.json describes the central API.
- schemas/error-envelope.schema.json defines the shared error envelope.
- api/contracts.py and api/versioning.py remain the source for route and version behavior.

## Simulator scenarios

- sim/scenarios/profile.schema.json defines the version-1 scenario manifest shape.
- sim/scenarios/profiles/v1.json is the checked-in version-1 catalog.
- sim/scenarios/catalog.py applies additional bounded runtime invariants that are not delegated to JSON Schema alone.

## Validation

Use the repository's focused tests for the relevant contract. For example, the hardware profile user guide documents the schema tests, while the simulator scenario guide documents deterministic replay tests. A schema-valid profile is only a valid description; it is not proof of driver implementation, target build, simulator fidelity, physical HIL, or production support.

Do not edit a published schema or versioned catalog in place when changing a contract. Introduce a reviewed version, update the corresponding validator and tests, and preserve old-version behavior for existing evidence.