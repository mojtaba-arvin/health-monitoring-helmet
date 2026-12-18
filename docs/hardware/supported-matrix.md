| Profile | Kind | Candidate | Descriptor | Compatible | Driver | Host | Target build | Simulator | Physical |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| renode-nrf52840-dk-simulator | simulator_target | Yes | No | No | No | No | No | No | No |
| stm32u585ci-compile-only | platform_compile_target | Yes | No | No | No | No | Yes | No | No |
| synthetic-mixed-vendor-example | synthetic_fixture | Yes | No | No | No | No | No | No | No |

## Built-in software driver catalog

The native resolver catalog is compiled into the OCI image. Its entries are metadata-only pins to source-controlled no_std crates; the resolver never loads or activates driver code. HOST_TESTED means deterministic host-side driver tests passed. The target-build column below means the standalone driver crate passes the pinned STM32U585CI compile check in T1; it does not mean the driver is linked into a runnable firmware image for that target.

| Driver ID | Version | Role / interface | Host conformance | Standalone target compile | OCI catalog metadata | Integrated firmware | Physical / HIL |
| --- | --- | --- | --- | --- | --- | --- | --- |
| adi.max86141.ppg | 0.1.0 | PPG / SPI | HOST_TESTED | Yes — STM32U585CI compile check | Yes | No | UNVERIFIED |
| tdk.icm42686.imu | 0.1.0 | IMU / I2C or SPI | HOST_TESTED | Yes — STM32U585CI compile check | Yes | No | UNVERIFIED |

Both entries are pinned to source commit 31d18acc59ffd8c06dc5d198f17e54b7e9e9d566, licensed under MPL-2.0, and contain no vendor firmware blobs. The MAX86141 driver requires caller-supplied optical/FIFO configuration and deliberately provides no defaults. The ICM-42686-P driver emits raw signed accelerometer/gyroscope counts only. Neither entry selects a board, pin map, power rail, sample rate, optical/mechanical stack, mounting transform, or calibration.

The current Renode and STM32U585CI profiles still declare **zero installed sensor devices**. No profile is promoted to compatible or physically supported by catalog publication. A real device connection must remain fail-closed until an exact profile is configured and the target firmware artifact is built and packaged before attachment. The catalog does not dynamically install drivers or flash firmware.

Physical support is **UNVERIFIED** for every listed profile unless an accepted, profile-specific manifest and exact assembly identity are recorded.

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
