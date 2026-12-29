# helmet-bsp-rp2040-pico

Compile-only BSP contract for the **Raspberry Pi Pico family (RP2040)**.

## Pinned target

- Board: Raspberry Pi Pico family, non-wireless, no-header reference variant; no physical revision is asserted.
- MCU: RP2040, dual Cortex-M0+.
- Rust target: `thumbv6m-none-eabi`.
- Rust toolchain: `1.88.0`.
- HAL/runtime: `embassy-rp 0.10.0`, `embassy-executor 0.10.0`, `embassy-time 0.5.1`. The RP HAL's `executor-thread` feature supplies the platform-specific executor/pender implementation; the direct executor dependency does not enable a second `platform-cortex-m` implementation.
- Flash: 2 MiB QSPI; SRAM: 264 KiB.
- Second-stage bootloader: Embassy `boot2-w25q080`, reserved in the 256-byte BOOT2 linker region.
- The target build emits an ELF only. No UF2 is flashed and no USB bootloader, DFU, board bring-up, or HIL acceptance is claimed.

## Declared hardware boundary

The public Pico Rev3 datasheet is used as a reference source, but the physical board revision is not claimed and PROFILE.board.revision remains None. The descriptor records the Pico/RP2040 documented GPIO, ADC, PWM, I2C, SPI, UART, USB and monotonic-timer facilities. It does not claim a sensor is installed: the device list is empty. PIO is documented as an RP2040 hardware facility but is not represented by the current shared `PlatformCapability` enum, so this BSP does not advertise it as an initialized capability.

The no-sensor example toggles the onboard LED on GPIO25. It does not access I2C, SPI, UART, ADC, PIO, USB, or any sensor. The contract initializer remains `NotAttempted`; runtime and physical evidence remain `None` / `UNVERIFIED`.

## Reproducible build

From this directory:

```sh
rustup target add --toolchain 1.88.0 thumbv6m-none-eabi
cargo +1.88.0 build --locked --release --target thumbv6m-none-eabi --features rp2040 --example no_sensor
cargo +1.88.0 test --locked --lib
python3 check_licenses.py
```

The `memory.x` file reserves 256 bytes at the start of flash for BOOT2 and describes the 2 MiB flash / 264 KiB SRAM map. Embassy's `boot2-w25q080` feature supplies the second-stage image used by its documented Pico configuration. The compile/link result is not a flash or boot test.

## Source references

- [Raspberry Pi Pico Rev3 datasheet](https://pip-assets.raspberrypi.com/categories/610-raspberry-pi-pico/documents/RP-008307-DS-3-pico-datasheet.pdf)
- [Pico board documentation](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html)
- [RP2040 datasheet](https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf)
- [Embassy RP 0.10.0 documentation](https://docs.rs/embassy-rp/0.10.0/embassy_rp/)
- [Embassy RP boot2 feature source](https://docs.rs/embassy-rp/0.10.0/src/embassy_rp/lib.rs.html)

No physical revision, sensor population, USB bootloader, UF2 flashing, or production-readiness claim is made. No physical HIL has been performed.


### Rust 1.88 dependency compatibility

The BSP pins the transitive fixed-point dependency to fixed 1.30.0. Embassy RP 0.10.0 permits this compatible release; newer fixed releases raise the compiler MSRV beyond the repository Rust 1.88 toolchain. Keep this exact pin and the committed Cargo.lock together unless the BSP toolchain policy is intentionally upgraded.
