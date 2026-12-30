# Universal sensor and platform ecosystem roadmap

**Status:** Research-backed implementation roadmap; not a supported-device list  
**Decision:** Proposed ADR 0030  
**Tracking:** [Issue #794](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/794)  
**Reviewed:** 2026-12-18

## Product objective

Support a broad and continuously expandable set of sensor components, MCU/board families, transports and mixed-vendor assemblies through explicit versioned profiles and project-owned role contracts.

“Universal” means the architecture can describe, qualify and integrate new combinations without redesigning domain logic. It does **not** mean every arbitrary sensor/board/bus combination is already implemented, electrically compatible, or plug-and-play. Compatibility is established for an exact tuple:

`profile revision + board/MCU revision + sensor part/revision + bus configuration + driver package digest + firmware/toolchain + evidence`

The resolver must reject unknown or incomplete required facts. We do not promise Cartesian-product support across every sensor, board, bus and firmware combination. A user may draft an unqualified profile, but activation requires the appropriate evidence.

## Evidence model

| Level | Meaning | Does not prove |
|---|---|---|
| DECLARED | Candidate identity/configuration entered | Schema validity or compatibility |
| SCHEMA_VALID | Descriptor passes versioned schema | Electrical compatibility or a working driver |
| CAPABILITY_COMPATIBLE | Roles, buses and platform capabilities match | Actual pin routing, voltage, timing or physical operation |
| DRIVER_IMPLEMENTED | Exact device driver exists behind a project-owned role contract | Conformance or target integration |
| HOST_CONFORMANT | Deterministic host/fault tests pass | Target timing, electrical or physical behavior |
| TARGET_BUILD_VERIFIED | Exact driver/profile/BSP/toolchain tuple builds | Runtime operation on the board |
| SIMULATOR_VERIFIED | Declared simulator model/subset passes | Physical behavior or calibration |
| PHYSICAL_HIL_ACCEPTED | Exact assembly passes profile-bound physical procedure | Scientific/clinical validity or regulatory certification |

These dimensions are independent. The UI and APIs must display the actual level and missing evidence, not collapse them into one “supported” boolean.

## Sensor taxonomy and intended catalog families

| Family | Role examples | Common interface patterns (not guarantees) | Initial priority |
|---|---|---|---|
| Inertial/motion | accelerometer, gyroscope, IMU, magnetometer, vibration, shock | I2C, SPI, interrupt, FIFO, sometimes I3C | P1 |
| Optical/photonic | raw PPG, optical AFE, pulse-oximeter front end, ambient light, RGB, proximity, ToF | I2C/SPI, GPIO interrupt, optical/mechanical constraints | P1 |
| Environmental | temperature, humidity, pressure, gas/VOC/CO2, particulate, sound, thermal array | I2C/SPI, UART, ADC, trigger | P1/P2 |
| Position/context | GNSS, ranging, rotary/linear encoders | UART, I2C, SPI, pulse capture, USB | P2 |
| Analog/electrical | ADC, DAC, strain/load/bridge, voltage/current/power | ADC, SPI/I2C converters, timer capture | P2 |
| Power/storage | fuel gauge, charger, battery/pack monitor, storage health | I2C/SMBus, ADC, GPIO, vendor PMIC buses | P2 |
| Human-interface/discrete | buttons, switches, contact/fit, occupancy, tamper | GPIO, I2C, capacitive interfaces | P2 |
| Specialist/research | bioimpedance, EDA, acoustic, ultrasonic, radar | device-specific and mixed interfaces | P2 after safety/privacy review |

A role names a raw physical quantity or discrete input. It must not imply a derived physiological, diagnostic, fall, safety or clinical conclusion.

## Transport coverage

The platform profile model should be able to describe, validate and test:

- I2C and SMBus-compatible devices, including address, speed mode, repeated-start and timeout requirements.
- SPI devices, including mode, frequency, chip-select, polarity/setup/hold and bit-order requirements at the BSP boundary.
- I3C where the target controller and driver provide the required capabilities.
- UART/serial devices, including framing, baud configuration and bounded parser behavior.
- USB device/host interfaces with explicit class and power requirements.
- BLE and other radio links as transport adapters, with security, pairing, privacy and partition semantics kept separate from sensor identity.
- GPIO, edge/level interrupts, pulse capture and quadrature inputs.
- ADC/DAC, analog front ends, DMA and timer-capture paths; these are platform capabilities, not generic I2C/SPI devices.
- Linux IIO and other OS-level adapter surfaces for host/SBC deployments.

Never treat a transport name as proof of electrical compatibility. Board pin routing, voltage domains, pull-ups, isolation, level shifting, clock accuracy, DMA/interrupt routing and power sequencing belong to the exact profile/BSP.

## Platform and BSP expansion

Research and qualify platform families incrementally. Candidate ecosystems include Nordic nRF, STM32, ESP32, RP2040-class, NXP, TI and Linux SBC/IIO. This is not a support claim for every chip or board in those families.

Each new BSP must pin:
- exact MCU/SoC and board/PCB revision;
- vendor SDK, compiler, linker and RTOS versions;
- memory map, startup code, clocks, timers and interrupt controller;
- DMA and peripheral instance capabilities;
- pin mux, voltage domains and electrical constraints;
- flash/storage geometry and power-loss behavior;
- bootloader, update and rollback contract;
- exact sensor/driver/profile build matrix.

A compile-only BSP is reported as compile-only. A Renode model is reported as simulator-only. Physical support is profile/assembly-specific and requires existing M4 evidence.

## Research-based priority sequence

### Wave 0 — Common contracts and matrix (P0)

- Stable role taxonomy and raw-sample semantics.
- Transport/platform capability vocabulary.
- Exact profile/driver/BSP/toolchain tuple and evidence model.
- License, source revision, firmware blob, package digest and trust metadata.
- Shared conformance contract with bounded acquisition, timebase, sequence, saturation, FIFO, stale/missing, reset and recovery behavior.

### Wave 1 — IMU and motion (P1)

Build on existing ICM-42686-P, BMI270 and LSM6DSOX implementations. Evaluate additional accelerometer/IMU families only after reviewing exact datasheets, errata, upstream driver revisions and licensing. Keep part-specific range, ODR, FIFO, interrupt and filter differences explicit; never normalize unlike parts into an unqualified common profile.

### Wave 2 — Optical and PPG (P1)

Build on existing MAX86141 and MAX30102 raw adapters. Evaluate additional optical front ends and sensor modules based on public datasheets, optical/mechanical constraints, source/license evidence and host tests. Raw optical counts remain raw; no heart-rate or SpO2 inference is introduced by a device driver.

### Wave 3 — Environmental (P1)

Add temperature, humidity, barometric pressure, ambient light, proximity and time-of-flight families. Prioritize parts with public datasheets and stable upstream support. Define units, conversion, oversampling, heater/self-test, calibration and stale behavior from exact datasheets.

### Wave 4 — Power/electrical (P2)

Add ADCs, current/voltage/power monitors, fuel gauges, charger state and battery telemetry. Keep calibration, shunt values, scaling, battery chemistry, cell topology and thresholds explicit profile facts; do not infer battery safety or runtime from nominal component data.

### Wave 5 — Position and specialist inputs (P2)

Evaluate GNSS, magnetometers, gas/air quality, particulate, thermal arrays, acoustic, ranging, bioimpedance, EDA and radar. Each specialty role requires its own privacy/safety review and must not be enabled merely because a vendor driver exists.

### Wave 6 — Platform and adapter ecosystem (P2)

Add Zephyr and Linux IIO bridges where they reduce maintenance and preserve the project-owned contract. Add MCU/BSP targets one exact toolchain/profile at a time. Avoid importing an entire upstream SDK into the product image unless required and redistribution is permitted.

## First candidate parts: official-source fact check

The following are **research candidates**, not supported or plug-and-play profiles. Candidates not yet implemented or qualified remain `RESEARCH_CANDIDATE`; implementing BME280 does not promote the other candidate parts. Facts below are taken from the manufacturers' official product pages/datasheets reviewed on 2026-12-18. Exact package order code, silicon revision, errata, board rails, pin mapping, license and driver revision still need to be pinned per proposed profile.

| Candidate | Officially documented interface / role facts | Engineering implication | Current project evidence |
|---|---|---|---|
| Bosch BME280 | Temperature, humidity and pressure; I2C up to 3.4 MHz and 3-/4-wire SPI up to 10 MHz; VDD 1.71–3.6 V and VDDIO 1.2–3.6 V. Current driver supports I2C and four-wire SPI only. Datasheet BST-BME280-DS001-24 Rev 1.24 (2024-02). https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme280-ds002.pdf | First environmental driver candidate; profile must express both supply domains, CSB power-on interface latch, non-floating SDO strap for I2C, and safe interface-pin states while VDDIO is off. Do not equate barometric pressure with validated altitude. | DRIVER_IMPLEMENTED / HOST_CONFORMANT (host suite only); target build, simulator and physical HIL remain UNVERIFIED. |
| Bosch BMI270 | Wearable-oriented 6-axis accelerometer/gyroscope; I2C/SPI and auxiliary interfaces. Bosch datasheet BST-BMI270-DS000-08 rev 1.6 (2026-03): https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmi270-ds000.pdf | Useful IMU family candidate; keep its ranges, ODR, FIFO, interrupts and auxiliary path distinct from other IMUs. Pin exact order code/configuration per profile. | Existing project driver crate/host tests; physical board integration remains unverified. |
| ST LSM6DSOX | 6-axis accelerometer/gyroscope; I2C, SPI and I3C; 9 KB FIFO. Datasheet DS12814 Rev 4 (2024-06). https://www.st.com/resource/en/datasheet/lsm6dsox.pdf | High-value candidate for validating I3C and FIFO capability modeling; do not infer support for every I3C controller. | Existing project driver crate/host tests; physical board integration remains unverified. |
| Analog Devices MAX30101 | Optical PPG front end; I2C; separate 1.8 V device and 5.0 V LED supplies. Datasheet Rev 3. https://www.analog.com/media/en/technical-documentation/data-sheets/MAX30101.pdf | Important example of optical/electrical/mechanical constraints: LED rail and optical stack belong in profile/BSP evidence, not just the I2C driver. | Upstream candidate only; do not confuse it with the existing MAX30102 adapter. |

These facts guide adapter and profile design only. Manufacturer specifications do not establish the performance of a particular module, carrier, wiring, optical stack, calibration, or complete helmet assembly. The first environmental implementation was the BME280 because it exercises a multi-channel family and both I2C/SPI while remaining bounded and independently testable. Its driver is now DRIVER_IMPLEMENTED / HOST_CONFORMANT (host suite only); target build, simulator and physical HIL remain UNVERIFIED. Follow-on parts such as BME680 require distinct source-backed contracts and do not inherit BME280 support or physical evidence. Neither part is a mandatory product sensor.

## Adapter architecture

```text
Sensor part / module
    |
Part-specific driver (registers, FIFO, interrupts, self-test)
    |
Transport adapter (I2C / SPI / I3C / UART / USB / BLE / ADC / GPIO)
    |
Board support package (pin mux, clocks, DMA, IRQ, power, storage)
    |
Project-owned typed sensor-role contract
    |
Acquisition/timebase + quality/fault semantics
    |
Domain processing (raw-input only; no vendor register knowledge)
```

Optional upstream bridges:
- Zephyr sensor API adapter: channels/attributes/triggers map into the project role contract.
- Linux IIO adapter: channel/raw/scale/trigger/buffer metadata map into the same role contract.
- Native no_std adapters remain available for constrained targets.

Do not make either Zephyr or Linux IIO a mandatory runtime dependency for all platforms.

## Driver lifecycle

1. Research exact datasheet revision, errata and part identity.
2. Review upstream implementation/source revision and license/redistribution terms.
3. Define device-specific config and role mapping; reject unknown ranges before I/O.
4. Implement bounded transport transactions and explicit fault mapping.
5. Add fake-register/FIFO/timebase tests and shared conformance tests.
6. Verify exact target build and toolchain.
7. Add deterministic simulation only when a suitable model exists; never substitute a fake for physical evidence.
8. Add signed/digest-pinned catalog metadata and build-time allowlist.
9. Add profile-specific physical evidence only after exact assembly and approved calibrated procedure exist.
10. Maintain deprecation, migration, anti-rollback and calibration invalidation when a part or driver is replaced.

## Candidate sources and upstream ecosystems

The initial source set is official and intentionally broad:
- Zephyr sensor API and supported sensor samples: https://docs.zephyrproject.org/latest/hardware/peripherals/sensor/index.html and https://docs.zephyrproject.org/latest/samples/sensor/index.html
- Zephyr per-device DeviceTree configuration: https://docs.zephyrproject.org/latest/hardware/peripherals/sensor/device_tree.html
- Linux IIO device classes and interfaces: https://docs.kernel.org/driver-api/iio/index.html
- Renode virtual sensor/environment model: https://renode.readthedocs.io/en/latest/basic/sensors.html

The upstream sources are rolling. A driver candidate becomes an implementation dependency only after an exact upstream revision, official datasheet/errata revision, license and target interface have been recorded. No source or binary is copied into this repository by this roadmap.

## Acceptance and governance

- Driver catalog remains metadata-only and exact-version pinned; it never loads arbitrary code.
- Resolver rejects unknown bus speed, missing capabilities, version mismatch, incompatible firmware/toolchain and insufficient conformance.
- Host conformance, target build, simulation and physical HIL are separate evidence levels.
- No runtime compilation, package download or driver installation after hardware connection.
- No unsupported sensor/board combination is labeled plug-and-play.
- Physical M4 (#80, #195, #196, #81) and scientific M5 (#82–#88) remain unchanged.
- Human data ingestion, physiological thresholds, diagnostic behavior, confirmed-fall classification and clinical claims remain disabled absent their existing approvals and evidence.


## BME680 low-gas driver status — 2026-12-28

Bosch lists software-reference ordering code `0 273 141 229` and alternate
ordering code `0 273 141 312`; both use an 8-pin metal-lid LGA package
(3.0 × 3.0 × 0.93 mm). These are datasheet reference codes only. No
board-specific procurement/population is selected, and the BME680 remains
`UNSET` / `UNVERIFIED` in both reference-design BOMs. The datasheet supply
ranges are VDD 1.71–3.6 V and VDDIO 1.2–3.6 V; they do not establish board rail
compatibility.

The BME680 software slice is now implemented as
`bosch.bme680.environment@0.1.0` at source revision
`b9e3646ac883dc185683a9fc02da47739054d425`. The pinned manufacturer reference
is Bosch Sensortec datasheet `BST-BME680-DS001-09 Rev 1.9 (2024-02)`.

The project driver accepts chip ID `0x61` and low-gas variant ID `0x00` only.
It supports bounded I2C (`0x76`/`0x77`) and four-wire SPI mode 0/3 register
access, full calibration-image identity, forced-mode polling, and explicit
reset/recovery faults. The HAL and simulator preserve raw T/P/H ADC fields,
raw gas ADC/range, and the separate gas-valid/heater-stable flags. The software
fixture uses synthetic calibration bytes and does not perform compensation,
gas resistance conversion, BSEC, IAQ, VOC, or concentration estimation.

**Evidence boundary:** the driver and deterministic fixture are software-only.
Target compilation, a selected module/order code, board pin/power integration,
physical calibration, accuracy, environmental safety, and physical HIL remain
unverified. BME688/high-gas variant ID `0x01` is rejected. This entry does not
authorize a hardware profile or a gas-safety claim.
