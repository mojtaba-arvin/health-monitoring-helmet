# nRF52840 firmware simulation target

This is a software-only Embassy firmware scaffold for the Renode nRF52840 DK model.

- Embassy nRF HAL is pinned to 0.8.0; the firmware lockfile records the complete dependency graph.
- Rust 1.83.0 is the project toolchain; the T2 cross-build is the compatibility proof.
- P0.13 is used only as LED1 on the Renode nRF52840 DK model. It is not a physical board, package, pinout or procurement selection.
- The firmware validates a static Renode-only platform profile before peripheral initialization; the profile exposes only the simulator LED output capability and contains no installed sensor descriptors.
- The firmware links the shared `helmet-core` and `helmet-hal` crates. Its power coordinator forwards only explicitly supplied qualified events; no voltage monitor, sensor-ready signal, persistent recovery, or physical driver is implemented by this scaffold.
- No sensors are configured, no physiological thresholds are implemented, and no health data is generated.
- The local alert state machine has no link-state input. Loss of connectivity cannot clear an active local alert.
- The exported boot counter is simulator evidence only. Renode success is not physical HIL, power, RF, optical-link, safety, clinical or production acceptance.

Build from the repository root with the pinned Rust toolchain, add target thumbv7em-none-eabihf, then run cargo build --manifest-path firmware/Cargo.toml --locked --target thumbv7em-none-eabihf --features nrf52840 --release.

Run the pinned Renode 1.17.1 nRF52840 DK boot check with Docker and arm-none-eabi-nm using bash firmware/renode/run.sh.
