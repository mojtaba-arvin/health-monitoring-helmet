# Adding a board-support package

This guide describes the repository's software integration path for a new MCU/BSP target. It does **not** select a physical board, establish electrical compatibility, or grant hardware acceptance.

The vendor-neutral boundary is defined in [the hardware platform contract](../architecture/hardware-platforms.md) and [the BSP contract crate](../../crates/helmet-bsp-contract/README.md). Vendor HAL types, peripheral handles, register maps, pin numbers, and board constants stay inside the BSP/driver adapter. `helmet-core` and application behavior consume project-owned HAL contracts only.

## 1. Establish the target identity and evidence boundary

Before adding code, identify what the proposed target actually represents:

- MCU/SoC family and exact order code, silicon revision, and primary datasheet/errata.
- Carrier-board identity and revision, if a physical board is actually selected.
- Target triple, pinned Rust toolchain, vendor HAL version/features, and license.
- Declared platform capabilities, board routing, clocks, rails, and device roles, with unknowns explicitly marked `UNVERIFIED` or `UNSET`.

A chip compile target is not a carrier board. If no carrier board has been selected, keep `board.selected=false`, `board.identity=null`, `devices=[]`, and `physical_status=UNVERIFIED`. Do not invent pins, rails, clocks, installed sensors, calibration, or RF capabilities. A successful compile-only matrix job does not establish runtime execution on the target or in an emulator.

## 2. Add a vendor-isolated BSP crate

1. Create a crate such as `crates/helmet-bsp-<vendor>`; depend inward on `helmet-hal` and `helmet-bsp-contract`.
2. Keep vendor HAL dependencies optional and behind target-specific Cargo dependencies/features.
3. Publish a static `HardwareProfile` and the required `BspDescriptor` / `BspContract` implementation.
4. Validate requested `ProfileRequirements` before hardware-dependent tasks start.
5. Return a `BspInitializationReport` that distinguishes declared capabilities from successfully initialized capabilities and roles.
6. Keep vendor-specific types inside the BSP. Never export them through `helmet-core`, `helmet-hal` role ports, or application APIs.

The shared contract is declarative and fail-closed. It does not probe a bus, inspect a silicon ID, test power integrity, or prove that a board routes an MCU peripheral.

## 3. Register an exact build profile

The build target set is declared in firmware/build-matrix.yaml. The planner requires an exact match with every buildable:true entry in docs/hardware/supported-matrix.yaml, and verifies that the source-proposal coverage map still assigns issue #935 to section 4 (MCU firmware).

Each profile pins:

- profile_id, profile_source, and manifest_path;
- target_triple, human-readable toolchain, actual cargo_toolchain, toolchain kind/version, and any installer version;
- explicit Cargo features, target kind/name (bin, example, or lib), artifact glob, and build kind;
- a committed Cargo.lock beside each standalone BSP manifest;
- an explicit emulator disposition (SUPPORTED or UNSUPPORTED) with a reason;
- driver_ids=[], installed_devices=[], and physical_status="UNVERIFIED" until separate evidence justifies a more specific state.

The YAML-suffixed build and support catalogs are JSON-compatible YAML documents. The Python planner intentionally parses their JSON subset so the CI job does not depend on an unpinned YAML parser. Keep the profile source SHA in the support catalog equal to the Git blob SHA of the referenced profile source.

## 4. Reproduce the current target builds

Stable Cortex-M targets use Rust 1.88.0 and locked dependencies. Example BSP builds use their explicit no_sensor example; library targets use --lib.

```sh
SOURCE_SHA="$(git rev-parse HEAD)"
python3 tools/firmware_matrix.py plan --repo-root . --source-sha "$SOURCE_SHA"
python3 tools/firmware_matrix.py build --repo-root . --profile-id rp2040-pico-compile-only --source-sha "$SOURCE_SHA" --output-dir dist/rp2040-pico-compile-only
python3 tools/firmware_matrix.py verify --manifest dist/rp2040-pico-compile-only/build-manifest.json
```

The ESP32-S3 target uses the pinned Espressif Rust toolchain installed by espup 0.19.0:

```sh
cargo install espup --version 0.19.0 --locked
espup install --targets esp32s3 --toolchain-version 1.100.0.0 --name esp --export-file "$HOME/export-esp.sh"
source "$HOME/export-esp.sh"
cargo +esp build -Zbuild-std=core,alloc --manifest-path crates/helmet-bsp-esp32s3/Cargo.toml --locked --target xtensa-esp32s3-none-elf --features esp32s3 --example no_sensor --release
```

espup installs the rust-src component as part of the Xtensa toolchain; do not run rustup component add against the custom toolchain. The ESP32-S3 toolchain alias is esp; the recorded toolchain identity remains esp-1.100.0.0. The build manifest fingerprints the actual rustc --version --verbose report together with the pinned installer, target, and toolchain metadata. The workflow sources the espup export file before both metadata inspection and compilation.

### nRF52840 Renode firmware target

The optional Renode boot/sensor-test harness is separate from the ordinary compile-only matrix build. It executes a software simulator model only; it does not establish physical-board runtime, sensor wiring, or HIL evidence.

```sh
bash firmware/renode/run.sh
```

The harness requires Docker plus `arm-none-eabi-nm`, `arm-none-eabi-readelf`, and `arm-none-eabi-objdump`. It builds with the `renode-sensor-test` feature by default. A Renode result is software simulation evidence only.

## 5. Run the exact firmware-matrix workflow locally

The matrix planner validates the source-proposal section, supported-board inventory, profile blob SHA, Cargo manifest, non-empty lockfile package graph, and all pinned toolchain inputs before a build. Use a full source SHA:

```sh
SOURCE_SHA="$(git rev-parse HEAD)"
python3 tools/firmware_matrix.py plan --repo-root . --source-sha "$SOURCE_SHA"
python3 tools/firmware_matrix.py build --repo-root . --profile-id stm32u585ci-compile-only --source-sha "$SOURCE_SHA" --output-dir dist/stm32u585ci-compile-only
python3 tools/firmware_matrix.py verify --manifest dist/stm32u585ci-compile-only/build-manifest.json
```

The GitHub Actions workflow is [firmware-matrix.yml](../../.github/workflows/firmware-matrix.yml). It runs on relevant PR/push paths and can be dispatched manually only when the supplied `source_sha` equals the selected workflow ref's exact SHA. It builds each declared profile, verifies the manifest, checks the firmware SBOM/license policy, and records supply-chain evidence. A queued workflow or generated plan is not a successful build.

### Build each declared profile

The matrix is the source of truth for buildable targets. Use the same exact source SHA for planning, building, and manifest verification; do not replace these commands with ad-hoc Cargo invocations that omit the profile's pinned toolchain or feature set.

```sh
for profile in \
  esp32s3-devkitc1-v1_1-n8r8-compile-only \
  nrf52840-dongle-compile-only \
  nucleo-h753zi-mb1364-compile-only \
  renode-nrf52840-dk-simulator \
  rp2040-pico-compile-only \
  stm32u585ci-compile-only \
  stm32wl55jc-compile-only
do
  python3 tools/firmware_matrix.py build --repo-root . --profile-id "$profile" --source-sha "$SOURCE_SHA" --output-dir "dist/$profile"
  python3 tools/firmware_matrix.py verify --manifest "dist/$profile/build-manifest.json"
done
```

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
