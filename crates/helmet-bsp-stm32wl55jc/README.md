# STM32WL55JC compile-only BSP

This crate adds a vendor-isolated compile target for the STMicroelectronics STM32WL55JC MCU. It does not select a carrier board, claim a physical assembly, initialize the RF front end, or provide a physical radio driver.

## Pinned target

- MCU: STM32WL55JC, 73-ball UFBGA package (UFBGA73, 5 x 5 mm).
- CPU built here: Cortex-M4 only. The silicon also contains a Cortex-M0+ core; this crate does not build or coordinate that second core.
- Rust target: thumbv7em-none-eabi.
- Rust toolchain: 1.88.0.
- Embassy HAL: embassy-stm32 0.5.0, feature stm32wl55jc-cm4.
- Build evidence target: compile-only; target runtime and physical HIL are not claimed.

No carrier board selected. The board identity is deliberately Unselected. ST's NUCLEO-WL55JC evaluation board is a separate product; this MCU-only profile does not select or inherit any carrier-board peripherals.

## Integrated sub-GHz radio facts

ST datasheet DS13293 Rev 5 documents the STM32WL55 sub-GHz radio over 150-960 MHz. LoRa supports 7.8-500 kHz bandwidth and spreading factors 5-12. The datasheet also documents FSK/GFSK transmit and receive, GMSK transmit, and BPSK transmit-only. The exact ranges are encoded in RADIO_CAPABILITIES and are bound to PROFILE_ID and the integrated-subghz-radio device instance.

The independent frequency and bandwidth ranges are envelopes, not a guarantee that every pair is valid. DS13293 notes that supported bandwidths scale with RF frequency below 400 MHz and some settings may be unavailable. A future physical adapter must validate the exact frequency/bandwidth combination and selected RF path. The internal radio command interface is not an external carrier-board SPI connector. The profile records the integrated radio as a device instance with no external bus requirement. It does not claim an antenna, matching network, regional RF compliance, LoRaWAN stack, installed sensors, BLE, or a tested RF link.

## Host radio contract

SubGhzRadio is an interface boundary only. The deterministic MockRadio exists under Rust test configuration and uses a fixed 128-byte test buffer. It does not transmit or receive RF; that buffer size is a host-test bound, not a silicon payload limit.

## Validation

- Host tests: cargo +1.88.0 test --manifest-path crates/helmet-bsp-stm32wl55jc/Cargo.toml --locked --lib
- Target compile: cargo +1.88.0 check --manifest-path crates/helmet-bsp-stm32wl55jc/Cargo.toml --locked --target thumbv7em-none-eabi --features stm32wl55jc-cm4
- Dependency license audit: python crates/helmet-bsp-stm32wl55jc/check_licenses.py --manifest-path crates/helmet-bsp-stm32wl55jc/Cargo.toml --locked --features stm32wl55jc-cm4 --toolchain 1.88.0

A successful target compile promotes software maturity only to TARGET_BUILD_VERIFIED. It does not promote PHYSICAL_STATUS beyond UNVERIFIED.

## References

- STMicroelectronics, DS13293 Rev 5, STM32WL55xx/STM32WL54xx datasheet, 20 December 2022, especially pp. 1, 13, 19, 24 and 147: https://www.st.com/resource/en/datasheet/stm32wl55jc.pdf
- STMicroelectronics, STM32WL55JC product and ordering information: https://www.st.com/en/microcontrollers-microprocessors/stm32wl55jc.html
- STMicroelectronics, NUCLEO-WL55JC data brief (evaluation board, not selected by this profile): https://www.st.com/resource/en/data_brief/nucleo-wl55jc.pdf
- Embassy STM32 0.5.0, STM32WL55JC Cortex-M4 documentation: https://docs.embassy.dev/embassy-stm32/0.5.0/stm32wl55jc-cm4/index.html
- Embassy STM32 0.5.0 Cargo metadata, STM32WL target mapping: https://docs.rs/crate/embassy-stm32/0.5.0/source/Cargo.toml.orig

References accessed 2026-12-25.
