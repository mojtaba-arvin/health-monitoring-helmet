# Helmet BSP Contract

This crate defines the shared, vendor-neutral contract consumed by Stage 4 board-support packages.

## Boundaries

- Hardware capabilities and device-role compatibility reuse `helmet-hal::platform`.
- Build metadata pins the target triple, Rust toolchain, source Git revision, profile, and enabled features.
- Compile-only, host-test, target-runtime, and physical-HIL evidence remain distinct.
- A compile-only build can support a target-build claim only; it cannot report initialized peripherals, runtime readiness, or physical acceptance.
- Physical HIL maturity requires both physical-HIL evidence and an explicit HIL-verified assembly status.
- The crate contains no vendor HAL, radio driver, peripheral probing, or board initialization implementation.

## Implementing a BSP

A concrete BSP publishes a `BspDescriptor`, implements `BspContract`, and returns a `BspInitializationReport` from its initializer. Consumers validate the descriptor against `ProfileRequirements` before starting hardware-dependent work, then validate the initialization report before treating requested roles as ready.

The contract is declarative. It does not prove electrical compatibility, assembly identity, sensor calibration, or HIL acceptance. Those require separately versioned evidence.
