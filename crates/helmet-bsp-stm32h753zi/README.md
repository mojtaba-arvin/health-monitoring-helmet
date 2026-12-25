# NUCLEO-H753ZI compile-only BSP

This crate pins the ST NUCLEO-H753ZI reference board (board reference MB1364) and its fitted STM32H753ZIT6 MCU (LQFP144). It is a compile/link target, not a claim that a physical board is attached or that any peripheral has been brought up.

## Exact target

- Board order code: NUCLEO-H753ZI.
- Board reference: MB1364. PCB revision is intentionally unspecified; only the board order code and reference are pinned.
- MCU order code: STM32H753ZIT6, LQFP144.
- CPU: Arm Cortex-M7 with FPU, up to 480 MHz.
- Flash: 2 MiB.
- RAM: 192 KiB TCM + 864 KiB user SRAM + 4 KiB backup SRAM.
- Embassy HAL: embassy-stm32 0.5.0 with the stm32h753zi and rt features. The single-core critical-section implementation is supplied by cortex-m 0.7.10 through its critical-section-single-core feature.
- Rust target: thumbv7em-none-eabi, exactly as listed in Embassy 0.5.0 build metadata. The FPU capability does not justify silently changing the HAL's published target ABI.
- Rust toolchain: 1.88.0.
- Transitive HAL interfaces are locked to embedded-hal 1.0.0 and embedded-hal-async 1.0.0; the lock also pins stm32-metapac 19.0.0.

The NUCLEO-H753ZI is an ST reference board with ST-LINK-V3E, USB OTG FS, Ethernet and expansion connectors. This BSP does not initialize or claim a working Ethernet, USB, debug-probe, or expansion-header driver. It declares no sensor devices and no external SDRAM/QSPI memory region.

## Linker memory map

The memory.x file is pinned to the STM32H753ZIT6 internal memory map in ST reference manual RM0433. The default runtime RAM region is the 512 KiB AXI SRAM; other banks are defined for explicit future section placement and are not silently pooled into one contiguous region.

| Region | Origin | Length |
|---|---:|---:|
| Flash (banks 1+2) | 0x08000000 | 2048 KiB |
| ITCM | 0x00000000 | 64 KiB |
| DTCM | 0x20000000 | 128 KiB |
| AXI SRAM (default RAM) | 0x24000000 | 512 KiB |
| SRAM1 | 0x30000000 | 128 KiB |
| SRAM2 | 0x30020000 | 128 KiB |
| SRAM3 | 0x30040000 | 32 KiB |
| SRAM4 | 0x38000000 | 64 KiB |
| Backup SRAM | 0x38800000 | 4 KiB |

The build script copies this board-specific memory.x into Cargo's linker search directory. The .cargo/config.toml applies cortex-m-rt's link.x script only when the explicit thumbv7em-none-eabi target is selected; host tests therefore remain native. The no_sensor example is a link smoke test only: it enters a WFI loop and initializes no hardware or sensor.

## Validation

Run from this crate directory:

- Host contract tests: cargo +1.88.0 test --locked --lib
- Target link check: cargo +1.88.0 build --locked --target thumbv7em-none-eabi --example no_sensor --features stm32h753zi
- Dependency license audit: python check_licenses.py --locked --features stm32h753zi --toolchain 1.88.0

A successful target build promotes software support maturity only to TARGET_BUILD_VERIFIED. PHYSICAL_STATUS remains UNVERIFIED until board-specific HIL evidence exists. No physical HIL has been performed.

## References

- STMicroelectronics, STM32H753ZI product page and device overview: https://www.st.com/en/microcontrollers-microprocessors/stm32h753zi.html
- STMicroelectronics, STM32H753xI datasheet DS12117 Rev 10: https://www.st.com/resource/en/datasheet/stm32h753zi.pdf
- STMicroelectronics, RM0433 Rev 9, memory map and SRAM architecture: https://www.st.com/resource/en/reference_manual/rm0433-stm32h742-stm32h743-753-and-stm32h750-value-line-advanced-armbased-32bit-mcus-stmicroelectronics.pdf
- STMicroelectronics, NUCLEO-H753ZI board product page (MB1364): https://www.st.com/content/st_com/en/products/evaluation-tools/product-evaluation-tools/mcu-mpu-eval-tools/stm32-mcu-mpu-eval-tools/stm32-nucleo-boards/nucleo-h753zi.html
- STMicroelectronics, UM2407 Rev 6, STM32H7 Nucleo-144 boards (MB1364): https://www.st.com/resource/en/user_manual/um2407-stm32h7-nucleo144-boards-mb1364-stmicroelectronics.pdf
- Embassy STM32 0.5.0 Cargo metadata, including stm32h753zi feature and thumbv7em-none-eabi target: https://docs.rs/crate/embassy-stm32/0.5.0/source/Cargo.toml.orig
- embedded-hal 1.0.0 API: https://docs.rs/embedded-hal/1.0.0/embedded_hal/
- embedded-hal-async 1.0.0 API: https://docs.rs/embedded-hal-async/1.0.0/embedded_hal_async/

References accessed 2026-12-25.
