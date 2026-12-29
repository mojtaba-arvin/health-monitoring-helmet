# helmet-bsp-esp32s3

Compile-only BSP contract for the **ESP32-S3-DevKitC-1 v1.1** reference board with an **ESP32-S3-WROOM-1-N8R8** module.

## Pinned software and board selection

- Board: ESP32-S3-DevKitC-1 v1.1; physical silkscreen/revision has not been inspected.
- Module: ESP32-S3-WROOM-1-N8R8 (8 MiB flash, 8 MiB PSRAM module variant).
- SoC: ESP32-S3; documented CPU clock capability up to 240 MHz. The smoke example uses the default HAL configuration and does not claim a measured 240 MHz operating point.
- Rust target: `xtensa-esp32s3-none-elf`.
- Xtensa toolchain: Espressif `esp-1.100.0.0`, installed by `espup 0.19.0`.
- HAL/runtime: `esp-hal 1.3.0`, `esp-rtos 0.5.0`, `embassy-executor 0.10.0`, `embassy-time 0.5.2`.
- Boot/linker scripts: `esp-bootloader-esp-idf 0.7.0`, which supplies `linkall.x` and the chip-specific boot memory layout.
- Board power input: USB 5 V; board regulation provides the module supply. No power-budget, thermal, brownout, or load test is claimed.
- The no-sensor example toggles GPIO4 as a generic header output. The DevKitC-1 v1.1 RGB LED is on GPIO38 and is not used by this example.

## Declared hardware boundary

The vendor-neutral profile records documented GPIO, I2C, SPI, UART, ADC, PWM, USB, DMA, watchdog, interrupt, and monotonic-timer facilities. The device list is empty; no sensors are installed or initialized by this BSP.

The ESP32-S3/module documentation includes Wi-Fi and Bluetooth LE capability, but this BSP deliberately excludes radio/network capabilities from its declared profile. No RF, antenna, network connectivity, throughput, regulatory, or physical radio acceptance is claimed. Board power behavior, clock accuracy, GPIO electrical behavior, and all peripheral operation remain physically unverified.

The contract initializer remains `NotAttempted`; runtime and physical evidence remain `None` / `UNVERIFIED`. The target artifact is compile/link evidence only, not a flashed or production-ready image.

## Reproducible build

Install the pinned Espressif Xtensa toolchain:

```sh
cargo +stable install espup --version 0.19.0 --locked
espup install --targets esp32s3 --toolchain-version 1.100.0.0
source "$HOME/export-esp.sh"
# espup installs rust-src as part of the Xtensa toolchain.
```

Then, from this directory:

```sh
cargo +esp build -Zbuild-std=core,alloc --locked --release --target xtensa-esp32s3-none-elf --features esp32s3 --example no_sensor
cargo +stable test --lib --locked
python3 check_licenses.py
```

No physical board bring-up, HIL, sensor calibration, Wi-Fi/BLE/RF test, UF2/DFU, or production acceptance is included.

## Official source references

- [ESP32-S3-DevKitC-1 user guide](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32s3/esp32-s3-devkitc-1/user_guide.html)
- [ESP32-S3-WROOM-1 datasheet](https://www.espressif.com/sites/default/files/documentation/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf)
- [ESP32-S3 datasheet](https://www.espressif.com/sites/default/files/documentation/esp32-s3_datasheet_en.pdf)
- [ESP32-S3 esp-hal 1.3.0 API](https://docs.espressif.com/projects/rust/esp-hal/1.3.0/esp32s3/esp_hal/)
- [esp-rtos 0.5.0 API](https://docs.espressif.com/projects/rust/esp-rtos/0.5.0/esp32s3/esp_rtos/)
- [espup 0.19.0 installation options](https://docs.rs/crate/espup/0.19.0)

The selected board/module revision is a software reference selection only; physical hardware identity and behavior remain unverified. No physical HIL has been performed.
