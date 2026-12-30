| Profile | Kind | Candidate | Descriptor | Compatible | Driver | Host | Target build | Simulator | Physical |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| esp32s3-devkitc1-v1_1-n8r8-compile-only | platform_compile_target | Yes | No | No | No | No | No | No | No |
| nrf52840-dongle-compile-only | platform_compile_target | Yes | No | No | No | No | Yes | No | No |
| nucleo-h753zi-mb1364-compile-only | platform_compile_target | Yes | No | No | No | No | No | No | No |
| renode-nrf52840-dk-simulator | simulator_target | Yes | No | No | No | No | Yes | No | No |
| rp2040-pico-compile-only | platform_compile_target | Yes | No | No | No | No | No | No | No |
| stm32u585ci-compile-only | platform_compile_target | Yes | No | No | No | No | Yes | No | No |
| stm32wl55jc-compile-only | platform_compile_target | Yes | No | No | No | No | No | No | No |
| synthetic-mixed-vendor-example | synthetic_fixture | Yes | No | No | No | No | No | No | No |

Physical support is **UNVERIFIED** for every listed profile unless an accepted, profile-specific manifest and exact assembly identity are recorded.

### esp32s3-devkitc1-v1_1-n8r8-compile-only

Identity: Espressif / ESP32-S3-DevKitC-1 v1.1 / ESP32-S3-WROOM-1-N8R8 / UNVERIFIED.
Source: `firmware/platforms/esp32s3/profile.json` at `5b5f98b631f3a70aba4628d6003e5590580218ec`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `firmware/platforms/esp32s3/profile.json`; source SHA `5b5f98b631f3a70aba4628d6003e5590580218ec`).

- Limitation: No Wi-Fi/BLE stack, RF performance, regulatory, sensor, or physical HIL claim.

### nrf52840-dongle-compile-only

Identity: Nordic Semiconductor / nRF52840 Dongle (PCA10059) / UNVERIFIED.
Source: `firmware/platforms/nrf52840_dongle/profile.json` at `eb84606ddd2fb5cfda83978527cf5279aff21afa`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `firmware/platforms/nrf52840_dongle/profile.json`; source SHA `eb84606ddd2fb5cfda83978527cf5279aff21afa`).
- target_build_verified: VERIFIED (source SHA `f0a498222f31e04d419614f86381832df8307a79`; [workflow run 52172424044](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/52172424044)).

- Limitation: BSP-only compile target; no sensor is installed and the exact physical dongle hardware revision must be read from its label.
- Limitation: Compile/link evidence does not verify the MBR/USB bootloader partition, DFU deployment, physical wiring, RF performance, regulatory compliance, or HIL.

### nucleo-h753zi-mb1364-compile-only

Identity: STMicroelectronics / NUCLEO-H753ZI (MB1364) / STM32H753ZIT6 / UNVERIFIED.
Source: `firmware/platforms/stm32h753zi/profile.json` at `b30c14e36f6224643e9d2ccfa3c6fbd4dbda6ab5`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `firmware/platforms/stm32h753zi/profile.json`; source SHA `b30c14e36f6224643e9d2ccfa3c6fbd4dbda6ab5`).

- Limitation: No Ethernet/USB runtime, external-memory, sensor, or physical HIL claim.

### renode-nrf52840-dk-simulator

Identity: Renode / nRF52840 DK simulator model / SIMULATOR_MODEL.
Source: `firmware/src/platform.rs` at `6445d9b65ef5645a5e3d8ac156385b510302c9a0`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `firmware/src/platform.rs`; source SHA `6445d9b65ef5645a5e3d8ac156385b510302c9a0`).
- target_build_verified: VERIFIED (source SHA `f0a498222f31e04d419614f86381832df8307a79`; [workflow run 52172424044](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/52172424044)).

- Limitation: Static Renode profile exposes GPIO output only and contains no installed sensor descriptors.
- Limitation: No physical board, assembly, sensor, calibration or HIL result is claimed.

### rp2040-pico-compile-only

Identity: Raspberry Pi / Pico (RP2040) / UNVERIFIED.
Source: `firmware/platforms/rp2040/profile.json` at `880c593bb950bbcacaaf6f085017a58e3b1badfa`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `firmware/platforms/rp2040/profile.json`; source SHA `880c593bb950bbcacaaf6f085017a58e3b1badfa`).

- Limitation: No PIO runtime, UF2 flashing, sensor, or physical HIL claim.

### stm32u585ci-compile-only

Identity: STMicroelectronics / STM32U585CI / UNVERIFIED.
Source: `firmware/platforms/second_vendor/profile.json` at `6131d8f8904a8fc4acbc3d2b711cd1b33e31674f`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `firmware/platforms/second_vendor/profile.json`; source SHA `6131d8f8904a8fc4acbc3d2b711cd1b33e31674f`).
- target_build_verified: VERIFIED (source SHA `f0a498222f31e04d419614f86381832df8307a79`; [workflow run 52172424044](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/52172424044)).

- Limitation: BSP-only compile target; no board is selected and no sensor is installed.
- Limitation: The build verifies compilation only; it does not establish hardware availability, electrical compatibility, host conformance or physical support.

### stm32wl55jc-compile-only

Identity: STMicroelectronics / STM32WL55JC MCU-only; no carrier selected / UNVERIFIED.
Source: `firmware/platforms/stm32wl55jc/profile.json` at `a58cbbbb057579f94c8a2e0f4caeedd9a225cc42`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `firmware/platforms/stm32wl55jc/profile.json`; source SHA `a58cbbbb057579f94c8a2e0f4caeedd9a225cc42`).

- Limitation: Integrated radio descriptor is silicon metadata only; no RF front end, antenna, radio driver, regulatory, LoRaWAN, sensor, or physical HIL claim.

### synthetic-mixed-vendor-example

Identity: Example Lab / Synthetic Carrier A / Synthetic MCU-X1 / UNVERIFIED.
Source: `examples/hardware-profile/synthetic-mixed-vendor/profile.json` at `278090e811f899ff8a4ab72b1e20f8b6e4ee9b60`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `examples/hardware-profile/synthetic-mixed-vendor/profile.json`; source SHA `278090e811f899ff8a4ab72b1e20f8b6e4ee9b60`).

- Limitation: Fictional example only; no physical carrier, MCU, sensor or assembly exists.
- Limitation: Schema validity is not capability compatibility, driver support, calibration or physical evidence.
