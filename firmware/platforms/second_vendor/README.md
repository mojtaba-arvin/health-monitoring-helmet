# Second-vendor STM32U585CI compile-only BSP

This directory records the compile-only reference profile for STM32U585CI, accepted as a build-verified software BSP target by ADR 0029.

## Reproducible target build

The BSP crate pins `embassy-stm32 = 0.5.0`, feature `stm32u585ci`, and the shared repository Rust 1.88.0 toolchain, used by both the nRF firmware and this compile-only BSP. The exact cross-build is:

```sh
rustup toolchain install 1.88.0 --profile minimal --component rustfmt --component clippy
rustup target add --toolchain 1.88.0 thumbv8m.main-none-eabihf
cargo +1.88.0 check --manifest-path crates/helmet-bsp-second-vendor/Cargo.toml --target thumbv8m.main-none-eabihf --features stm32u585ci --locked
```

The CI suite also runs the host profile-validation tests, target clippy, and the dependency license allowlist check.

## Support boundary

- The profile is chip-level and compile-only; no carrier board is selected.
- `devices` is empty. No PPG, IMU, BLE radio, IrDA transceiver, battery, charger or alert actuator is claimed.
- The shared profile validator rejects BLE and PPG requirements because this candidate profile does not declare them.
- `TARGET_BUILD_VERIFIED` means only that the exact target build passed on the pinned toolchain. It is not physical board, electrical, sensor, calibration, HIL, safety or clinical acceptance.
- Physical status remains `UNVERIFIED` until the applicable assembly and evidence procedures pass.

Primary sources: [STMicroelectronics STM32U585CI](https://www.st.com/en/microcontrollers-microprocessors/stm32u585ci.html), [Embassy STM32 0.5.0 chip features](https://docs.rs/crate/embassy-stm32/0.5.0/features), and [Embassy license](https://github.com/embassy-rs/embassy).
