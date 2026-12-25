# Board and target support catalog

This catalog describes repository-owned build targets and their evidence levels. A compile-only or simulator profile is not a physical board selection, assembled product, installed sensor set, or supported hardware configuration.

The authoritative machine-readable inventory is [supported-matrix.yaml](../hardware/supported-matrix.yaml). The build profiles are declared in [tools/firmware_matrix.py](../../tools/firmware_matrix.py) and exercised by [firmware-matrix.yml](../../.github/workflows/firmware-matrix.yml).

## Build targets

| Profile ID | Target / toolchain | Build kind | Evidence currently recorded | Physical / installed-device state |
|---|---|---|---|---|
| `renode-nrf52840-dk-simulator` | `thumbv7em-none-eabihf`, Rust `1.88.0`, feature `nrf52840` | Firmware binary for a Renode nRF52840 DK model | Target build: `UNVERIFIED`; simulator execution: `UNVERIFIED` in the support matrix | `UNVERIFIED`; no installed sensor descriptors; simulator model only |
| `nrf52840-dongle-compile-only` | `thumbv7em-none-eabihf`, Rust `1.88.0`, feature `nrf52840-dongle` | BSP `no_sensor` binary | Target build: `UNVERIFIED`; no exact-head build evidence recorded yet | `UNVERIFIED`; PCA10059 model selected, physical revision unknown; `devices=[]` |
| `stm32u585ci-compile-only` | `thumbv8m.main-none-eabihf`, Rust `1.88.0`, feature `stm32u585ci` | BSP library compile target | `TARGET_BUILD_VERIFIED` by [firmware-matrix/CI run 49211651696](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/49211651696), source SHA `829965ec443383f9b42cebf6319112450d5748ae` | `UNVERIFIED`; no carrier board selected; `devices=[]` |

### BSP examples and source profiles

- [Vendor-neutral BSP contract](../../crates/helmet-bsp-contract/README.md) — capability, build-provenance, initialization, and evidence-level interfaces.
- [Second-vendor STM32U585CI BSP source](../../crates/helmet-bsp-second-vendor/src/lib.rs) — compile-only MCU capability declaration; no carrier-board or sensor claim.
- [Second-vendor profile](../../firmware/platforms/second_vendor/profile.json) — `board.selected=false`, `devices=[]`, and `physical_status=UNVERIFIED`.
- [nRF52840 Dongle profile](../../firmware/platforms/nrf52840_dongle/README.md) — PCA10059 compile-only target; physical revision remains unverified, with no installed sensors or DFU/HIL claim.
- [Second-vendor build instructions](../../firmware/platforms/second_vendor/README.md) — pinned Embassy HAL, Rust toolchain, and target triple.
- [nRF52840 Renode firmware scaffold](../../firmware/README.md) — software simulator target with no installed sensor descriptors.

## Resolver driver metadata

These entries are metadata/conformance records, not proof that a physical device is installed or included in target firmware.

| Driver ID | Version | Catalog evidence | Image state | Target firmware included | Physical status |
|---|---:|---|---|---|---|
| `adi.max86141.ppg` | `0.1.0` | `HOST_TESTED` | `METADATA_ONLY` | No | `UNVERIFIED` |
| `bosch.bme280.environment` | `0.1.0` | `HOST_TESTED` | `METADATA_ONLY` | No | `UNVERIFIED` |
| `tdk.icm42686.imu` | `0.1.0` | `HOST_TESTED` | `METADATA_ONLY` | No | `UNVERIFIED` |
| `ublox.max-m10s.gnss` | `0.1.0` | `UNVERIFIED` | `METADATA_ONLY` | No | `UNVERIFIED` |

## Evidence vocabulary

The BSP contract uses distinct evidence levels:

- `HostTest`: host-side tests passed.
- `CompileOnly`: the exact declared target compiled.
- `TargetRuntime`: code executed on the declared target.
- `PhysicalHil`: the exact identified physical assembly passed its HIL procedure.

These levels are not interchangeable. In particular:

- `TARGET_BUILD_VERIFIED` is a target compilation result, not a physical board selection.
- A Renode model is a simulator, not a physical board or a sensor accuracy test.
- `physical_status=UNVERIFIED` remains unchanged until the exact assembly and accepted physical evidence are recorded.
- Empty `devices` means no installed sensors are declared. Do not infer sensor support from a driver metadata entry.

## How to add or replace a target

Follow [Adding a board-support package](ADDING_A_BOARD.md) and [Adding a sensor implementation](ADDING_A_SENSOR.md). Keep board, MCU, driver, sensor, calibration, simulator, target-build, and physical HIL evidence separately versioned. Unknowns remain `UNVERIFIED`; no example in this catalog is a product BOM or a claim of clinical, safety, RF, or regulatory acceptance.
