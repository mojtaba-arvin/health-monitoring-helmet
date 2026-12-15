# Contributing hardware support

This guide defines the repository contribution path for adding a board, MCU, sensor, transport or complete mixed-vendor profile. Hardware neutrality is an extension policy, not a promise that arbitrary parts are drop-in compatible.

## Contribution sequence

1. **Open a scoped Issue.** Name the device role or platform boundary, exact owned paths, upstream datasheet/errata, dependencies, tests, license review and physical evidence boundary. Keep one implementation or decision per task where practical.
2. **Read the contracts.** Start with `docs/architecture/hardware-platforms.md`, `schemas/hardware-profile.schema.json`, `schemas/device-descriptor.schema.json`, `crates/helmet-hal/src/lib.rs`, `crates/helmet-hal/src/bus.rs` and `docs/hardware/driver-conformance.md`.
3. **Create a profile descriptor.** Describe the actual part's role, vendor/model/revision, interfaces, bus identity, pins, clock, rails, voltage domains, measurement units/range/rate, timestamp behavior, calibration needs and explicit unknowns. Keep instance serials and physical evidence out of the reusable profile.
4. **Implement one adapter.** Add a focused driver/BSP crate. Keep register maps, vendor SDK types, board pin constants and peripheral handles inside the adapter. Implement the existing role port rather than changing consumers to depend on a vendor type.
5. **Add metadata, not arbitrary execution.** Add an exact driver catalog manifest with immutable source revision, exact version, hash/provenance, license, role/interface compatibility, firmware/toolchain bounds, dependencies, conformance level and limitations. The catalog is metadata-only.
6. **Run conformance and fault tests.** Use host fakes for normal samples, boundaries, malformed packets, bus timeout/cancellation, saturation, missing/stale data, FIFO overflow, reset and recovery. Verify monotonic timestamp and sequence, configuration identity, bounded memory and no stale replay.
7. **Build the exact declared target.** Record target triple, toolchain, profile hash, driver pins and build output. A host build is not a target build.
8. **Run simulation where supported.** Record simulator and model coverage; do not describe a simulator result as physical acceptance.
9. **Complete profile-specific physical review separately.** Pin/rail/clock/thermal/mechanical/isolation analysis and HIL evidence must identify the exact assembled profile and instance. Do not copy evidence from a different board or sensor revision.
10. **Submit a normal PR.** Link the Issue, list owned paths and exact evidence, include tests and limitations, and preserve the separate M4/M5 gates. Merge only through repository-required exact-head checks.

## Required descriptor content

At minimum, a device descriptor contains:

- Stable device ID and role (for example `ppg` or `imu`).
- Vendor, model and hardware revision; unknown values are explicit `UNSET`/`UNVERIFIED` objects.
- Exact driver ID/version/source/license; optional package hash only when computed from the actual artifact.
- Supported interface(s), bus ID, address/chip-select and pin names.
- Electrical supply and I/O voltage ranges, maximum current, level shifting, isolation and power rail.
- Measurement quantity, unit, raw range, sample-rate range, resolution, timestamp semantics and saturation behavior.
- Calibration requirement and references to real versioned artifacts.
- Provenance sources and extension fields.

Do not infer a supported sensor from a profile label or from a catalog row. A profile can be schema-valid while its driver is absent or untrusted.

## Board and MCU contribution

A new board/BSP must explicitly declare available platform capabilities: buses, GPIO, interrupt routing, timers, DMA, monotonic clock, watchdog, nonvolatile storage and power control as applicable. Unsupported capabilities remain absent; they must not be emulated with unsafe no-op implementations.

Keep platform dependencies below the HAL boundary. A board-specific build must prove the declared target and exact profile constraints. Avoid leaking vendor SDK types into `helmet-core` or application-facing sensor contracts.

## Licensing and supply-chain review

Record SPDX license identifiers, source URLs and immutable source revisions. Identify proprietary SDKs, firmware blobs, redistributable binaries, attribution and toolchain constraints. Do not check in confidential vendor files, credentials, private keys or restricted datasheets. A package without a verified license/source pin remains untrusted and must not be activated.

## Definition of done

- [ ] Issue scope and owned paths are explicit.
- [ ] Descriptor/profile validates against the current schema.
- [ ] Driver metadata is exact, pinned and license-reviewed.
- [ ] Adapter implements the stable HAL role contract.
- [ ] Shared host-fake conformance and driver-specific fault tests pass.
- [ ] Target build and simulator states are recorded separately.
- [ ] Compatibility limitations and unsupported capabilities are documented.
- [ ] Physical evidence is bound to the exact instance when physical claims are made.
- [ ] PR exact-head CI and merge gate pass.
- [ ] Issue, plan provenance and branch lifecycle are reconciled after merge.

## Safety and evidence boundary

No contributor may assert clinical validity, PPE compliance, impact protection, electrical safety, optical safety, calibration accuracy, production readiness or physical sensor support from schema validation, host tests, build success, catalog metadata or simulation alone. Preserve unknowns and fail closed when a required fact is missing.