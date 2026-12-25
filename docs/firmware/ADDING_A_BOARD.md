# Adding a board-support package

This guide describes the repository's software integration path for a new MCU/BSP target. It does **not** select a physical board, establish electrical compatibility, or grant hardware acceptance.

The vendor-neutral boundary is defined in [the hardware platform contract](../architecture/hardware-platforms.md) and [the BSP contract crate](../../crates/helmet-bsp-contract/README.md). Vendor HAL types, peripheral handles, register maps, pin numbers, and board constants stay inside the BSP/driver adapter. `helmet-core` and application behavior consume project-owned HAL contracts only.

## 1. Establish the target identity and evidence boundary

Before adding code, identify what the proposed target actually represents:

- MCU/SoC family and exact order code, silicon revision, and primary datasheet/errata.
- Carrier-board identity and revision, if a physical board is actually selected.
- Target triple, pinned Rust toolchain, vendor HAL version/features, and license.
- Declared platform capabilities, board routing, clocks, rails, and device roles, with unknowns explicitly marked `UNVERIFIED` or `UNSET`.

A chip compile target is not a carrier board. If no carrier board has been selected, keep `board.selected=false`, `board.identity=null`, `devices=[]`, and `physical_status=UNVERIFIED`. Do not invent pins, rails, clocks, installed sensors, calibration, or RF capabilities.

## 2. Add a vendor-isolated BSP crate

1. Create a crate such as `crates/helmet-bsp-<vendor>`; depend inward on `helmet-hal` and `helmet-bsp-contract`.
2. Keep vendor HAL dependencies optional and behind target-specific Cargo dependencies/features.
3. Publish a static `HardwareProfile` and the required `BspDescriptor` / `BspContract` implementation.
4. Validate requested `ProfileRequirements` before hardware-dependent tasks start.
5. Return a `BspInitializationReport` that distinguishes declared capabilities from successfully initialized capabilities and roles.
6. Keep vendor-specific types inside the BSP. Never export them through `helmet-core`, `helmet-hal` role ports, or application APIs.

The shared contract is declarative and fail-closed. It does not probe a bus, inspect a silicon ID, test power integrity, or prove that a board routes an MCU peripheral.

## 3. Register an exact build profile

The current build matrix is the `PROFILE_BUILDS` tuple in `tools/firmware_matrix.py`. Add one entry only when its source profile, manifest, lockfile, toolchain, target, features, and artifact glob are present and deterministic.

Each entry pins:

- `profile_id`, `profile_source`, and `manifest_path`;
- `target_triple`, `toolchain`, and explicit Cargo `features`;
- `artifact_glob` and `build_kind`;
- `driver_ids=[]`, `installed_devices=[]`, and `physical_status="UNVERIFIED"` until separate evidence justifies a more specific state.

Keep a `Cargo.lock` beside the BSP manifest. Update the firmware support matrix only with evidence tied to the exact source SHA and target. A successful target compile may establish `TARGET_BUILD_VERIFIED`; it does not establish runtime, physical assembly, HIL, or sensor support.

## 4. Reproduce the current reference builds

Use Rust 1.88.0, the exact target triple, and locked dependencies.

### nRF52840 Renode firmware target

This is a software-only Renode nRF52840 DK model. The current firmware profile exposes the simulator LED capability only; it has no installed sensor descriptors and is not a physical board selection.

```sh
rustup toolchain install 1.88.0 --profile minimal --component rustfmt --component clippy
rustup target add --toolchain 1.88.0 thumbv7em-none-eabihf
cargo build --manifest-path firmware/Cargo.toml --locked --target thumbv7em-none-eabihf --features nrf52840 --release
```

The optional Renode boot/sensor-test harness is separate from the ordinary build:

```sh
bash firmware/renode/run.sh
```

It requires Docker plus `arm-none-eabi-nm`, `arm-none-eabi-readelf`, and `arm-none-eabi-objdump`. The harness builds with the `renode-sensor-test` feature by default. A Renode result is software simulation evidence only.

### STM32U585CI compile-only BSP target

This is an MCU compile target, not a selected carrier board. The profile has no installed devices and explicitly does not claim BLE, power control, calibration, or physical acceptance.

```sh
rustup target add --toolchain 1.88.0 thumbv8m.main-none-eabihf
cargo +1.88.0 check --manifest-path crates/helmet-bsp-second-vendor/Cargo.toml --target thumbv8m.main-none-eabihf --features stm32u585ci --locked
```

The locked firmware-matrix build uses the same pinned toolchain and target, and emits an SBOM plus a provenance manifest.

## 5. Run the exact firmware-matrix workflow locally

The matrix planner validates the profile and all pinned source/lockfile inputs before a build. Use a full source SHA:

```sh
SOURCE_SHA="$(git rev-parse HEAD)"
python3 tools/firmware_matrix.py plan --repo-root . --source-sha "$SOURCE_SHA"
python3 tools/firmware_matrix.py build --repo-root . --profile-id stm32u585ci-compile-only --source-sha "$SOURCE_SHA" --output-dir dist/stm32u585ci-compile-only
python3 tools/firmware_matrix.py verify --manifest dist/stm32u585ci-compile-only/build-manifest.json
```

The GitHub Actions workflow is [firmware-matrix.yml](../../.github/workflows/firmware-matrix.yml). It runs on relevant PR/push paths and can be dispatched manually only when the supplied `source_sha` equals the selected workflow ref's exact SHA. It builds each declared profile, verifies the manifest, checks the firmware SBOM/license policy, and records supply-chain evidence. A queued workflow or generated plan is not a successful build.

## 6. Keep evidence levels separate

The BSP contract defines distinct evidence levels:

| Evidence | What it establishes | What it does not establish |
|---|---|---|
| `HostTest` | Host-side contract tests passed | Target compilation or runtime |
| `CompileOnly` | The declared target compiles | Peripheral initialization or target runtime |
| `TargetRuntime` | Code executed on the declared target | Physical assembly or HIL |
| `PhysicalHil` | The exact identified assembly passed its HIL procedure | Clinical accuracy or regulatory approval |

The current [support catalog](board-catalog.md) records the exact state of each example. Keep `physical_status=UNVERIFIED` until a physical assembly and its evidence are independently identified and accepted. Do not promote a compile-only profile to a physical support claim.

## 7. Before declaring a BSP supported

- [ ] The BSP crate is vendor-isolated and depends on project-owned contracts.
- [ ] Profile schema, capabilities, roles, and initialization report are validated fail-closed.
- [ ] The exact toolchain, target, Cargo features, manifest, lockfile, and artifact are pinned.
- [ ] Host conformance tests cover missing capabilities, unavailable roles, and initialization failures.
- [ ] The firmware matrix produces and verifies an exact-SHA manifest and SBOM.
- [ ] The support catalog links to the profile and exact build evidence.
- [ ] Physical, calibration, RF, power, and HIL claims remain `UNVERIFIED` unless separately evidenced.

See also [Adding a sensor implementation](ADDING_A_SENSOR.md), [the sensor contract requirements](../../contracts/sensors/README.md), and [the hardware support matrix](../hardware/supported-matrix.yaml).
