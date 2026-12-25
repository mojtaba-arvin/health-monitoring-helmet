| Profile | Kind | Candidate | Descriptor | Compatible | Driver | Host | Target build | Simulator | Physical |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| nrf52840-dongle-compile-only | platform_compile_target | Yes | No | No | No | No | No | No | No |
| renode-nrf52840-dk-simulator | simulator_target | Yes | No | No | No | No | No | No | No |
| stm32u585ci-compile-only | platform_compile_target | Yes | No | No | No | No | Yes | No | No |
| synthetic-mixed-vendor-example | synthetic_fixture | Yes | No | No | No | No | No | No | No |

Physical support is **UNVERIFIED** for every listed profile unless an accepted, profile-specific manifest and exact assembly identity are recorded.

### nrf52840-dongle-compile-only

Identity: Nordic Semiconductor / nRF52840 Dongle (PCA10059) / UNVERIFIED.
Source: `firmware/platforms/nrf52840_dongle/profile.json` at `7755e2d30bafed73052f7eef6bd659500360f2d3`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `firmware/platforms/nrf52840_dongle/profile.json`; source SHA `7755e2d30bafed73052f7eef6bd659500360f2d3`).

- Limitation: BSP-only compile target; no sensor is installed and the exact physical dongle hardware revision must be read from its label.
- Limitation: Compile/link evidence does not verify the MBR/USB bootloader partition, DFU deployment, physical wiring, RF performance, regulatory compliance, or HIL.

### renode-nrf52840-dk-simulator

Identity: Renode / nRF52840 DK simulator model / SIMULATOR_MODEL.
Source: `firmware/src/platform.rs` at `5f38b7e9fa4824330fbf922cfb96fc8ac2373a87`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `firmware/src/platform.rs`; source SHA `5f38b7e9fa4824330fbf922cfb96fc8ac2373a87`).

- Limitation: Static Renode profile exposes GPIO output only and contains no installed sensor descriptors.
- Limitation: No physical board, assembly, sensor, calibration or HIL result is claimed.

### stm32u585ci-compile-only

Identity: STMicroelectronics / STM32U585CI / UNVERIFIED.
Source: `firmware/platforms/second_vendor/profile.json` at `5f38b7e9fa4824330fbf922cfb96fc8ac2373a87`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `firmware/platforms/second_vendor/profile.json`; source SHA `5f38b7e9fa4824330fbf922cfb96fc8ac2373a87`).
- target_build_verified: VERIFIED ([workflow run 49211651696](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/49211651696); commit `829965ec443383f9b42cebf6319112450d5748ae`; target `thumbv8m.main-none-eabihf`).

- Limitation: BSP-only compile target; no board is selected and no sensor is installed.
- Limitation: The build verifies compilation only; it does not establish hardware availability, electrical compatibility, host conformance or physical support.

### synthetic-mixed-vendor-example

Identity: Example Lab / Synthetic Carrier A / Synthetic MCU-X1 / UNVERIFIED.
Source: `examples/hardware-profile/synthetic-mixed-vendor/profile.json` at `5f38b7e9fa4824330fbf922cfb96fc8ac2373a87`.
Physical status: **UNVERIFIED**.

- candidate: VERIFIED (source `examples/hardware-profile/synthetic-mixed-vendor/profile.json`; source SHA `5f38b7e9fa4824330fbf922cfb96fc8ac2373a87`).

- Limitation: Fictional example only; no physical carrier, MCU, sensor or assembly exists.
- Limitation: Schema validity is not capability compatibility, driver support, calibration or physical evidence.
