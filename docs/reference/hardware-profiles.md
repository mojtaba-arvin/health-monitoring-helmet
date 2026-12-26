# Hardware profile and support reference

A hardware profile is a reusable design description. A device instance is one observed assembly. Physical evidence is a procedure-bound record for an exact profile revision and exact instance. These objects are deliberately separate.

## Authoritative sources

- profiles/catalog.yaml — software component and simulation catalog.
- docs/hardware/supported-matrix.yaml — machine-readable evidence and support matrix.
- docs/firmware/board-catalog.md — firmware build targets and evidence vocabulary.
- docs/hardware/PROFILE-USER-GUIDE.md — complete profile builder workflow.
- schemas/hardware-profile.schema.json — profile structure.
- schemas/profile-catalog.schema.json — catalog structure.
- schemas/device-descriptor.schema.json — device role and descriptor metadata.
- schemas/hardware-instance.schema.json — instance identity.
- schemas/physical-evidence.schema.json — accepted physical/HIL evidence.

## Maturity and evidence states

The profile workflow distinguishes DRAFT, SCHEMA_VALID, CAPABILITY_COMPATIBLE, DRIVER_IMPLEMENTED, HOST_CONFORMANT, TARGET_BUILD_VERIFIED, SIMULATOR_VERIFIED, and DEPRECATED.

These states are not interchangeable:

- Schema validity means the profile payload conforms to its schema.
- Capability compatibility means declared requirements resolve against known capabilities.
- Driver implementation and host conformance are software evidence.
- TARGET_BUILD_VERIFIED means the exact declared target compiled.
- SIMULATOR_VERIFIED means the declared simulator subset passed.
- Physical support requires an accepted physical evidence manifest bound to the exact assembly and profile revision.

The support matrix tracks physical_status separately. A compile-only target, a Renode model, a software driver catalog entry, or a deterministic fixture does not establish physical support. UNVERIFIED remains the correct state until physical evidence is reviewed and accepted.

## Profile builder

The local builder is available at /profile-builder and creates immutable DRAFT revisions. It does not discover hardware, execute drivers, flash firmware, activate a device, measure voltage rails, calibrate sensors, or establish HIL. The compatibility preview is declarative; the native resolver is a separate software operation.

The Dashboard selection check requires TARGET_BUILD_VERIFIED. It still reports physical support as NOT_ESTABLISHED. The activation route intentionally returns 501 Not Implemented.

For the guided workflow, see [Create and review a hardware profile](../how-to/create-hardware-profile.md).