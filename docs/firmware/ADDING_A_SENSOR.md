# Adding a sensor implementation

This guide describes how to add a sensor implementation without changing the project's vendor-neutral processing core. A sensor is supported by a documented device role and evidence, not merely by its commercial name or a metadata entry.

Read [the sensor contract requirements](../../contracts/sensors/README.md), [the raw-sample contract](../../contracts/sensors/raw-sample-contract.md), and [the hardware platform contract](../architecture/hardware-platforms.md) before adding a device.

## 1. Start with a real, revision-pinned contract

Add one YAML contract under `contracts/sensors/` for each implementation that is actually being developed. Record:

- project-owned role (for example `ppg`, `imu`, `environmental`, or a separately approved new role);
- exact vendor/model, datasheet revision, and hardware revision;
- measured quantity and unit, supported sample-rate range, valid range, and sourced noise/accuracy data;
- interface and bus/address or chip-select requirements;
- timestamp origin, sequence semantics, FIFO/overflow behavior, saturation and disconnect behavior;
- self-test, calibration, power/logic constraints, driver version, and license/attribution.

Unknown values must be explicitly `UNVERIFIED` or `UNSET`. Do not infer a part, sample rate, range, noise figure, calibration, bus voltage, pin, or electrical compatibility from a product-family name. Link to authoritative manufacturer documentation; do not copy restricted datasheets into the public repository.

## 2. Implement the existing role port

The application-facing sensor boundary is defined by `helmet-hal`. A physical driver and the deterministic simulator implement the same project-owned role port. Keep vendor register maps, SDK types, peripheral handles, and pin mappings inside the driver/BSP crate.

Preserve the raw-sample contract:

- monotonic acquisition timestamp in microseconds;
- per-device increasing sequence number;
- explicit status for missing, stale, saturated, invalid, transport, device, and FIFO faults;
- raw PPG channel/LED-slot/ADC-count identity or raw three-axis accelerometer/gyroscope counts;
- acquisition-configuration identity.

A non-valid port result is represented as `Unavailable(status)`. Never return a fabricated sample when a queue is empty or a port is faulted; never zero-fill missing data or coerce a fault into a healthy reading.

## 3. Bind a device through a profile

A profile uses `helmet_hal::platform::DeviceDescriptor` to declare one installed instance:

- `instance_id`: stable, profile-local key;
- `role`: project-owned device role;
- `identity`: actual vendor/model identity;
- `driver_id` and `driver_version`: exact implementation identity;
- `required_capabilities`: platform facilities required by the driver.

The BSP declares its capabilities. The application declares `ProfileRequirements`. Call `validate_profile` before hardware-dependent tasks start; missing capabilities, unavailable roles, invalid identities, and duplicate instance IDs must fail closed.

A metadata-only catalog entry is not a bound device. Keep `devices=[]` and driver selections empty when no exact profile-to-device binding exists. Do not enable dynamic driver loading or activate a device solely because a candidate appears in `profiles/catalog.yaml`.

## 4. Add deterministic tests and simulator fixtures

The implementation should prove software contract behavior without physical hardware:

1. Validate the descriptor and exact profile/driver identity.
2. Exercise timestamp and sequence monotonicity.
3. Preserve raw values and acquisition configuration.
4. Inject missing, stale, saturated, invalid, transport, device, and FIFO faults.
5. Exercise bus errors, overflow, reset/recovery, and bounded buffering.
6. Verify that unsupported roles/capabilities are rejected rather than silently emulated.
7. Add deterministic simulator fixtures for normal and fault cases, using explicit seeds and timestamps.

Use the shared role-contract conformance suite and the relevant algorithm regression tests. Host tests and simulator tests establish software behavior only; they do not prove physical sensor conformance, calibration, physiological accuracy, or HIL acceptance.

## 5. Keep the current catalog evidence honest

The repository's [supported hardware matrix](../hardware/supported-matrix.yaml) currently records metadata-only driver entries:

| Driver ID | Catalog evidence | Target firmware | Physical status |
|---|---|---|---|
| `adi.max86141.ppg` | `HOST_TESTED` | Not included | `UNVERIFIED` |
| `bosch.bme280.environment` | `HOST_TESTED` | Not included | `UNVERIFIED` |
| `tdk.icm42686.imu` | `HOST_TESTED` | Not included | `UNVERIFIED` |
| `ublox.max-m10s.gnss` | `UNVERIFIED` | Not included | `UNVERIFIED` |

These entries are resolver metadata, not a claim that the drivers are built into target firmware or that any physical sensor is installed. Preserve the matrix's separate dimensions for host conformance, target build, simulator, physical HIL, and calibration.

## 6. Required evidence before increasing support maturity

- [ ] The exact device and datasheet revision are identified and licensed for the intended use.
- [ ] The YAML sensor contract records sourced values and explicit unknowns.
- [ ] The driver implements the existing project-owned role port.
- [ ] Host conformance and fault-injection tests pass.
- [ ] A deterministic simulator fixture preserves the same sample and fault semantics.
- [ ] The profile binds the exact driver to an identified platform capability set.
- [ ] The target build and provenance manifest pass for the exact source SHA.
- [ ] Physical assembly, calibration, and HIL evidence are separately recorded before any physical-support claim.

No software-only step authorizes procurement, physical operation, human-data collection, clinical claims, or regulatory claims.
