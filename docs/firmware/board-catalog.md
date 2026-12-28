# Board and target support catalog

This catalog separates declared board/MCU identity, target compilation, emulator availability, runtime evidence, and physical acceptance. Compile-only profiles do not establish physical possession, sensor installation, electrical compatibility, HIL, clinical accuracy, or regulatory acceptance.

## Build targets

The exact build set is loaded from firmware/build-matrix.yaml and must match every buildable:true profile in supported-matrix.yaml. The source proposal coverage check binds the matrix to section 4 (MCU firmware) of the maintained product-proposal coverage map.

| Profile ID | Board / MCU | Target triple | Toolchain | Cargo target | Emulator disposition | Target-build evidence | Physical / device state |
|---|---|---|---|---|---|---|---|
| esp32s3-devkitc1-v1_1-n8r8-compile-only | ESP32-S3-DevKitC-1 v1.1 / WROOM-1-N8R8 | xtensa-esp32s3-none-elf | esp-1.100.0.0 via espup 0.19.0 | no_sensor example | UNSUPPORTED; no maintained emulator in CI | PR exact-head matrix run 52186713416: build and manifest verification passed; mainline signed-artifact read-back pending | UNVERIFIED; no installed sensors, RF, Wi-Fi/BLE stack, or HIL claim |
| nrf52840-dongle-compile-only | nRF52840 Dongle (PCA10059) | thumbv7em-none-eabihf | Rust 1.88.0 | no_sensor binary | UNSUPPORTED; compile-only | Mainline run 52172424044: build, signing, and read-back passed | UNVERIFIED; model selected, physical revision unknown, devices=[] |
| nucleo-h753zi-mb1364-compile-only | NUCLEO-H753ZI (MB1364) / STM32H753ZIT6 | thumbv7em-none-eabi | Rust 1.88.0 | no_sensor example | UNSUPPORTED; no verified emulator in CI | PR exact-head matrix run 52186713416: build and manifest verification passed; mainline signed-artifact read-back pending | UNVERIFIED; no installed sensors or HIL claim |
| renode-nrf52840-dk-simulator | Renode nRF52840 DK model | thumbv7em-none-eabihf | Rust 1.88.0 | firmware binary | SUPPORTED; runtime execution is separate and remains unverified | Mainline run 52172424044: build, signing, and read-back passed | Simulator model only; no physical board or installed sensor descriptors |
| rp2040-pico-compile-only | Raspberry Pi Pico (RP2040) | thumbv6m-none-eabi | Rust 1.88.0 | no_sensor example | UNSUPPORTED; no verified emulator in CI | PR exact-head matrix run 52186713416: build and manifest verification passed; mainline signed-artifact read-back pending | UNVERIFIED; no physical revision, sensors, PIO runtime, or HIL claim |
| stm32u585ci-compile-only | STM32U585CI MCU-only | thumbv8m.main-none-eabihf | Rust 1.88.0 | BSP library | UNSUPPORTED; no maintained emulator declared | Mainline run 52172424044: build, signing, and read-back passed | UNVERIFIED; no carrier board or installed devices |
| stm32wl55jc-compile-only | STM32WL55JC MCU-only; no carrier selected | thumbv7em-none-eabi | Rust 1.88.0 | BSP library | UNSUPPORTED; no verified emulator in CI | PR exact-head matrix run 52186713416: build and manifest verification passed; mainline signed-artifact read-back pending | UNVERIFIED; integrated sub-GHz radio descriptor only, no external RF path |

### BSP examples and source profiles

- [Vendor-neutral BSP contract](../../crates/helmet-bsp-contract/README.md) — capability, build-provenance, initialization, and evidence-level interfaces.
- [ESP32-S3 BSP and build instructions](../../crates/helmet-bsp-esp32s3/README.md) and [profile](../../firmware/platforms/esp32s3/profile.json).
- [RP2040 Pico BSP and build instructions](../../crates/helmet-bsp-rp2040-pico/README.md) and [profile](../../firmware/platforms/rp2040/profile.json).
- [STM32H753ZI BSP and build instructions](../../crates/helmet-bsp-stm32h753zi/README.md) and [profile](../../firmware/platforms/stm32h753zi/profile.json).
- [STM32WL55JC BSP and radio boundary](../../crates/helmet-bsp-stm32wl55jc/README.md) and [profile](../../firmware/platforms/stm32wl55jc/profile.json).
- [Second-vendor STM32U585CI BSP source](../../crates/helmet-bsp-second-vendor/src/lib.rs) — compile-only MCU capability declaration; no carrier-board or sensor claim.
- [Second-vendor BSP profile](../../firmware/platforms/second_vendor/profile.json) — board.selected=false, devices=[], and physical_status=UNVERIFIED.
- [Second-vendor BSP README](../../firmware/platforms/second_vendor/README.md) — exact STM32U585CI compile-only command and explicit support boundary.
- [nRF52840 Dongle profile](../../firmware/platforms/nrf52840_dongle/profile.json) — PCA10059 compile-only target; physical revision remains unverified.
- [nRF52840 Renode firmware scaffold](../../firmware/README.md) and [Renode harness](../../firmware/renode/run.sh) — simulator model, not physical acceptance.

## Resolver driver metadata

These entries are metadata/conformance records, not proof that a physical device is installed or included in target firmware.

| Driver ID | Version | Catalog evidence | Image state | Target firmware included | Physical status |
|---|---:|---|---|---|---|
| adi.max86141.ppg | 0.1.0 | HOST_TESTED | METADATA_ONLY | No | UNVERIFIED |
| bosch.bme280.environment | 0.1.0 | HOST_TESTED | METADATA_ONLY | No | UNVERIFIED |
| tdk.icm42686.imu | 0.1.0 | HOST_TESTED | METADATA_ONLY | No | UNVERIFIED |
| ublox.max-m10s.gnss | 0.1.0 | UNVERIFIED | METADATA_ONLY | No | UNVERIFIED |

## Evidence vocabulary

The BSP contract uses distinct evidence levels:

- `HostTest`: host-side tests passed.
- `CompileOnly`: the exact declared target compiled.
- `TargetRuntime`: code executed on the declared target.
- `PhysicalHil`: the exact identified physical assembly passed its HIL procedure.

These levels are not interchangeable. In particular:

- TARGET_BUILD_VERIFIED is a target compilation result, not a physical board selection.
- An available emulator is not evidence that its runtime scenario has passed.
- physical_status=UNVERIFIED remains unchanged until the exact assembly and accepted physical evidence are recorded.
- Empty devices means no installed sensors are declared. Do not infer sensor support from a driver metadata entry.

## How to add or replace a target

Follow [Adding a board-support package](ADDING_A_BOARD.md) and [Adding a sensor implementation](ADDING_A_SENSOR.md). Keep board, MCU, driver, sensor, calibration, simulator, target-build, and physical HIL evidence separately versioned. Unknowns remain UNVERIFIED; no example in this catalog is a product BOM or a claim of clinical, safety, RF, or regulatory acceptance.
