# helmet-bsp-nrf52840-dongle

Vendor-isolated, compile-only BSP for Nordic's nRF52840 Dongle (PCA10059).

- Target: `thumbv7em-none-eabihf`
- Toolchain: Rust `1.88.0`
- HAL: `embassy-nrf 0.8.0`
- Firmware smoke binary: `no_sensor` (a no sensor compile/link smoke test; active-low LD1 on P0.06 only)
- Physical status: `UNVERIFIED`; no physical dongle revision, assembly, or HIL result is recorded.
- Installed devices: none.

The host library implements the shared `helmet-bsp-contract` and deliberately
returns `NotAttempted` from initialization. The target binary is only a
compile/link smoke artifact; it is not a PCA10059 DFU package and must not be
flashed. The SoC memory map does not reserve the board's MBR/USB bootloader.

See [the platform profile and evidence boundary](../../firmware/platforms/nrf52840_dongle/README.md).
