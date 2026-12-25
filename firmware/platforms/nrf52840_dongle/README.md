# nRF52840 Dongle (PCA10059) — compile-only profile

This is a software target profile for the Nordic nRF52840 Dongle. It is not a
record of a physical unit owned, inspected, assembled, or tested by this
repository. The physical hardware revision must be read from the label on each
dongle; it is deliberately recorded as **UNVERIFIED**.

## Source-pinned board facts

- Board model: Nordic Semiconductor nRF52840 Dongle, PCA10059.
- Reference documentation: *nRF52840 Dongle User Guide*, document revision
  v1.0.0. The guide notes that the hardware revision is printed on the dongle.
- MCU: nRF52840, Arm Cortex-M4F, 1 MiB flash and 256 KiB RAM.
- LD1 is an active-low user LED on P0.06.
- SW1 is the user button on P1.06; reset is SW2 on P0.18.
- The board exposes GPIO on its castellated edge and provides USB device and
  2.4 GHz radio hardware. The capability declaration is not RF, USB, or
  regulatory acceptance evidence.

Primary references:

- [Nordic nRF52840 Dongle User Guide](https://infocenter.nordicsemi.com/pdf/nRF52840_Dongle_User_Guide_v1.0.pdf)
- [Nordic nRF52840 Product Specification](https://infocenter.nordicsemi.com/pdf/nRF52840_PS_v1.0.pdf)
- [Nordic buttons and LEDs reference](https://docs.nordicsemi.com/r/bundle/ug_nrf52840_dongle/page/ug/nrf52840_dongle/hw_button_led.html)

## Build

The pinned target is `thumbv7em-none-eabihf`, Rust 1.88.0, and
`embassy-nrf 0.8.0`. The `no_sensor` binary blinks only the documented
on-board LD1 output; no sensor is installed or initialized.

```sh
cargo +1.88.0 build --locked \
  --manifest-path crates/helmet-bsp-nrf52840-dongle/Cargo.toml \
  --target thumbv7em-none-eabihf \
  --features nrf52840-dongle \
  --release
```

## Evidence boundary

- The linker memory map describes the nRF52840 SoC address space only. It does
  **not** reserve the PCA10059 MBR/USB bootloader region or define a revision-
  specific DFU application offset.
- The produced binary is a compile/link smoke artifact, **not a flashable DFU
  image**. Do not flash it to a dongle.
- No USB DFU package, BLE stack, 802.15.4 stack, NFC runtime, RF performance,
  regulatory compliance, sensor integration, calibration, battery behavior,
  physical assembly, or HIL result is claimed.
- `physical_status` remains `UNVERIFIED`; a target build cannot promote it.
