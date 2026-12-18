# ADR 0030 — Universal sensor-driver ecosystem and compatibility matrix

- **Status:** PROPOSED — SOFTWARE ARCHITECTURE DECISION FOR REVIEW
- **Date:** 2026-12-18
- **Issue:** #794
- **Parent:** Hardware-platform Epic #580
- **Builds on:** ADR 0006, ADR 0020, ADR 0028, ADR 0029
- **Scope:** Sensor-role taxonomy, adapter architecture, driver discovery, platform compatibility, and staged ecosystem expansion. This ADR does not select a physical product BOM or claim universal plug-and-play support.

## 1. Decision question

How can the project support a broad and continuously expanding set of sensor components, MCU/board families, buses, and mixed-vendor assemblies without coupling domain logic to vendor register maps or pretending that every Cartesian combination is compatible?

## 2. Research evidence

The following primary sources were reviewed on 2026-12-18:

| Source | Supported fact | Design consequence |
|---|---|---|
| Zephyr Project, Sensors documentation, latest documentation (accessed 2026-12-18), https://docs.zephyrproject.org/latest/hardware/peripherals/sensor/index.html | The sensor API models channels, attributes and triggers and exposes a common way to read/configure sensor devices. | Use role/channel contracts above vendor-specific register drivers. |
| Zephyr Project, DeviceTree sensor configuration, latest documentation (accessed 2026-12-18), https://docs.zephyrproject.org/latest/hardware/peripherals/sensor/device_tree.html | DeviceTree describes per-device bindings and bus/device configuration, including sensor-specific operating options. | Keep board wiring, bus frequency, interrupt pins and per-device configuration in versioned profiles/BSP descriptions, not in domain algorithms. |
| Linux kernel, Industrial I/O documentation, current documentation (accessed 2026-12-18), https://docs.kernel.org/driver-api/iio/index.html | IIO covers ADC/DAC, accelerometers, gyros/IMUs, pressure, light, proximity, temperature, magnetometers and related data-conversion devices; I2C/SPI are common transports. | Use a transport-neutral role model that can be implemented by embedded HALs and Linux IIO adapters. |
| Renode, Sensors and virtual environment documentation, latest documentation (accessed 2026-12-18), https://renode.readthedocs.io/en/latest/basic/sensors.html | Renode can model virtual environmental conditions such as temperature and humidity for simulated sensors. | Add deterministic simulator adapters for supported model subsets, while keeping simulator evidence separate from physical evidence. |
| Bosch Sensortec, BME280 datasheet BST-BME280-DS001-24 Rev 1.24 (2024-02), https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme280-ds002.pdf | BME280 combines temperature, humidity and pressure channels; I2C supports up to 3.4 MHz and 3-/4-wire SPI up to 10 MHz; VDD is 1.71–3.6 V and VDDIO is 1.2–3.6 V. | Candidate for first environmental adapter; profiles must model both rails, the power-on CSB interface latch, the SDO address strap, and safe pin states while VDDIO is off. |
| STMicroelectronics, LSM6DSOX datasheet DS12814 Rev 4 (2024-06), https://www.st.com/resource/en/datasheet/lsm6dsox.pdf | LSM6DSOX is a 6-axis IMU with I2C/SPI/I3C and a 9 KB FIFO. | Candidate for testing richer bus/FIFO capability declarations; no support claim follows from the datasheet. |
| Analog Devices, MAX30101 datasheet Rev 3, https://www.analog.com/media/en/technical-documentation/data-sheets/MAX30101.pdf | MAX30101 is an I2C optical module with separate 1.8 V device and 5 V LED supplies. | Candidate for modeling optical and power-domain constraints; not interchangeable with MAX30102. |
| Bosch Sensortec, BMI270 datasheet BST-BMI270-DS000-08, document revision 1.6 (2026-03), https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmi270-ds000.pdf | BMI270 is a wearable 6-axis IMU with I2C/SPI and auxiliary interfaces. | Candidate for continued IMU family coverage; exact order code and part configuration must be pinned before implementation. |
| Zephyr Project, sensor sample catalogue (accessed 2026-12-18), https://docs.zephyrproject.org/latest/samples/sensor/index.html | Upstream examples span inertial, environmental, optical, pressure, power-monitoring and other sensor families. | Prioritize families with reusable upstream driver and sample coverage, subject to license and exact revision review. |

**Source limitations:** URLs using `latest` are rolling documentation, not immutable source revisions. Before importing or redistributing any upstream driver, record the exact upstream commit/release, datasheet revision, SPDX license, notice obligations, firmware blobs, and package digest. No upstream driver is presumed compatible with this repository's HAL merely because it exists upstream.

## 3. Decision

Adopt an open, layered sensor ecosystem with five independent axes:

1. **Sensor role contract:** vendor-neutral typed channels, raw representation, units/scale provenance, timestamps, sequence, quality/fault state, bounded acquisition and recovery semantics.
2. **Concrete device driver:** part/revision-specific register protocol, identity probe, configuration validation, FIFO/interrupt handling and raw sample conversion.
3. **Transport adapter:** I2C, SPI, I3C, UART, USB, BLE, GPIO/interrupt, ADC and platform-specific high-speed interfaces. Unsupported electrical details must be explicit at the BSP boundary.
4. **Platform/BSP profile:** MCU/SoC, board revision, pin routing, bus instances, clocks, DMA, interrupt routing, power rails, storage and firmware/toolchain identity.
5. **Evidence and trust:** exact immutable source and package pins, license/redistribution review, conformance, target build, simulator and physical evidence. Catalog discovery remains metadata-only; it does not load or execute code.

The compatibility unit is a **specific profile + exact device revision + exact driver package + platform/BSP + firmware/toolchain tuple**. Do not generate or imply support for the Cartesian product of all known sensors and boards. Each tuple must pass explicit capability and evidence checks.

### 3.1 Sensor taxonomy

The catalog and roadmap MUST support extensible role families, including:

- **Inertial and orientation inputs:** accelerometer, gyroscope, IMU, magnetometer, inclinometers and vibration/shock.
- **Optical and photonic inputs:** PPG, pulse-oximeter front ends, ambient light, RGB/color, proximity, optical interrupters and time-of-flight.
- **Environmental inputs:** temperature, humidity, barometric pressure, gas/VOC/CO2, particulate matter, sound level and thermal arrays.
- **Position and motion context:** GNSS, ranging, wheel/rotary encoders and external positioning sources.
- **Analog and electrical acquisition:** ADC, DAC, bridge/strain/load cells, voltage/current/power monitors and generic analog front ends.
- **Power and storage telemetry:** battery fuel gauges, charger state, cell/pack monitors, temperature and storage-health signals.
- **Human-interface and discrete state:** buttons, switches, contact/fit/occupancy, GPIO and tamper inputs.
- **Specialty and future roles:** bioimpedance, electrodermal, acoustic, ultrasonic, radar and other devices only after a dedicated safety/privacy/evidence review.

A sensor role is not a physiological interpretation. Raw PPG, for example, is not heart rate or SpO2; an IMU stream is not a confirmed fall. Existing no-threshold and no-clinical-claim rules remain in force.

### 3.2 Transport and platform axes

The software architecture must not assume a single bus. First-class profile declarations should cover I2C, SPI, I3C, UART, USB, BLE, GPIO/interrupt and ADC. DMA, timer capture, parallel interfaces and vendor-specific high-speed interfaces are modeled as explicit platform capabilities rather than silently coerced into I2C/SPI.

Candidate platform families for research and staged build proof include Nordic nRF, STM32, ESP32, RP2040-class, NXP, TI and Linux SBC/IIO. These are ecosystem research targets, not a declaration that all variants, boards or toolchains are supported. Each BSP must pin exact silicon/board revision, compiler/SDK/RTOS, memory map, startup/linker configuration, clocks, interrupt model, power behavior and tested interfaces.

### 3.3 Evidence ladder

Every catalog/profile tuple must expose independent states:

1. `DECLARED` — an operator or candidate record names a part/interface; no compatibility claim.
2. `SCHEMA_VALID` — versioned descriptor passes schema and structural validation.
3. `CAPABILITY_COMPATIBLE` — declared roles, buses and platform capabilities match; this is not electrical proof.
4. `DRIVER_IMPLEMENTED` — exact part/revision driver exists behind the project-owned role contract.
5. `HOST_CONFORMANT` — shared deterministic conformance and fault-injection suite passes.
6. `TARGET_BUILD_VERIFIED` — exact profile/driver/BSP/firmware/toolchain tuple builds.
7. `SIMULATOR_VERIFIED` — a declared simulator subset passes; this is not physical verification.
8. `PHYSICAL_HIL_ACCEPTED` — exact inspected assembly and calibrated, profile-bound evidence pass the existing human/physical gate.

States are not a single inferred boolean. A target build does not imply simulator coverage; simulation does not imply physical support. Missing, stale, revoked, mismatched or unknown evidence fails closed.

### 3.4 Driver packaging and trust

- Catalog entries pin exact semantic version, immutable source revision, package digest, dependencies, license, firmware blobs, toolchain/profile compatibility and known limitations.
- No wildcard/latest resolution, unreviewed download, arbitrary upload, dynamic code loading or runtime compilation.
- Firmware drivers are statically linked or selected at build time through a reviewed allowlist and trust-root/signature policy.
- Driver update and rollback preserve compatibility floors, revocation and schema/firmware compatibility; incompatible rollback is rejected.
- The OCI product may include reviewed metadata and statically linked drivers. Metadata inclusion alone is not executable support.

## 4. Priority and sequencing

Priorities are based on role reuse, upstream driver maturity, availability of public datasheets, software testability, and cross-platform leverage. They are not clinical-value rankings.

| Wave | Priority | Scope | Initial candidate families / examples | Exit evidence |
|---|---|---|---|---|
| 0 | P0 | Normalize role/channel/fault contracts, transport capability model, catalog/profile tuple, license and provenance gates | Existing PPG/IMU contracts; I2C/SPI/ADC/GPIO abstractions | Schema, golden fixtures, fail-closed resolver and reusable conformance |
| 1 | P1 | Inertial/motion ecosystem | Existing ICM-42686-P, BMI270, LSM6DSOX; evaluate ADXL362/372, LIS2DH/LIS2DW12 and other upstream-supported families | Per-part datasheet/license review, host conformance, target build and simulator subset |
| 2 | P1 | Optical/PPG ecosystem | Existing MAX86141 and MAX30102; evaluate MAX30101 and other optical AFE families | Raw FIFO/channel fidelity, saturation/missing/stale/fault tests; no inferred physiology |
| 3 | P1 | Environmental and context | BME280/BME680, SHT3x/SHT4x, DPS310, BMP-family, temperature, ambient light, proximity and ToF families | Explicit units/ranges/configuration from datasheets; bounded polling/trigger tests |
| 4 | P2 | Electrical and power telemetry | ADCs, INA219-class current/voltage monitors, fuel gauges, charger and battery monitor families | Scaling provenance, calibration metadata, brownout/fault semantics and target proof |
| 5 | P2 | Position and specialist sensing | GNSS, magnetometer, gas/air quality, particulate, thermal array, acoustic, ranging, bioimpedance and radar | Separate role ADR, privacy/safety review, licensing and device-specific test plan |
| 6 | P2 | Platform/BSP expansion | Nordic, STM32, ESP32, RP2040-class, NXP, TI and Linux IIO adapters | Exact SDK/toolchain pins, build matrices, board-specific capabilities and HIL only for named assemblies |

Do not create a driver crate for every marketing variant. Prefer a family driver only when datasheets demonstrate a stable shared register/protocol contract; keep per-part quirks and feature flags explicit. Do not merge unrelated parts into one driver merely because they share a sensor role.

## 5. Alternatives considered

### A. One bespoke HAL and driver per board/sensor pair

Rejected as the primary model. It duplicates domain logic, makes combinations unmanageable and couples application behavior to vendor-specific code. It may still be used for a genuinely unique peripheral when no stable family abstraction exists.

### B. Adopt Zephyr sensor API as the only internal API

Rejected. Zephyr provides broad driver coverage and a useful channel/attribute/trigger model, but the project must retain its Rust `no_std` contracts, deterministic host/simulator reuse, current firmware and Linux integration options. An optional Zephyr adapter may bridge to the project-owned roles; Zephyr is not the sole domain contract.

### C. Adopt Linux IIO as the only internal API

Rejected. IIO is valuable for Linux-hosted sensors and a broad device class taxonomy, but it does not directly serve all embedded/no_std MCU targets or replace board-specific BSP and RTOS integration.

### D. Project-owned role contracts with upstream adapters

Accepted. It preserves deterministic domain semantics and enables adapters for Zephyr, Linux IIO, vendor SDKs and native embedded drivers. It requires more conformance and adapter maintenance, but makes evidence and failure behavior explicit.

## 6. Failure modes and controls

| Failure | Detection | Required control | Verification |
|---|---|---|---|
| Wrong part/revision or counterfeit/unknown identity | ID probe and profile identity mismatch | Reject before configuration; preserve observed identity | Fake register tests, malformed identity, physical receiving inspection |
| Bus electrical mismatch or missing pull-up/level translation | Profile capability mismatch; later instrumented electrical checks | No software-only physical pass; profile-specific electrical design | Schema/resolver tests then HIL |
| Stale, duplicated, reordered or regressed samples | Timestamp/sequence invariants | Explicit stale/missing/fault state; never replay as current | Property and fault-injection tests |
| FIFO overrun, saturation or partial transfer | Device status, bounded transaction result | Surface overrun/saturation/partial read; bounded recovery | Host conformance and target tests |
| Unsupported register/config option | Datasheet-backed allowed range | Reject before bus I/O | Boundary tests |
| Driver package tampering or revoked key | Digest/signature/trust-root check | Fail closed; no dynamic load | Hash/signature/revocation tests |
| License or firmware-blob redistribution violation | Manifest and notice audit | Exclude package until rights are clear | Catalog policy tests and release audit |
| Simulator model mistaken for hardware evidence | Evidence-level provenance | Preserve separate simulator and physical states | Evidence-manifest validator |
| Sensor replacement invalidates calibration | Profile/part/revision/digest change | Mark dependent calibration/evidence stale | Profile migration and replacement tests |
| One bad device stalls multi-sensor acquisition | Per-device bounded queues/timeouts | Isolate faults; retain healthy peers and explicit partial state | Multi-instance concurrency/fault tests |

## 7. Implementation plan

1. **Catalog taxonomy and matrix:** extend metadata schema with stable role taxonomy, transport capability, family identity and explicit evidence-state dimensions without changing the existing fail-closed resolver semantics.
2. **Adapter bridges:** define optional Zephyr and Linux IIO adapter crates/modules with no dependency from `helmet-core`; retain native adapters for constrained targets.
3. **Conformance expansion:** add reusable tests for channels, units/raw scales, timestamp/sequence, fault taxonomy, trigger/FIFO, reset, bounded memory and per-device isolation.
4. **Driver waves:** implement one exact device at a time; each part requires immutable datasheet/source/license evidence, host conformance, target build, and simulator support when a suitable model exists.
5. **BSP matrix:** add platform family support through compile-only and test-board targets before claiming any profile.
6. **Dashboard discovery:** expose evidence-level and exact tuple explanations; never auto-select latest or activate a manually declared driver.
7. **Physical acceptance:** keep #80/#195/#196/#81 profile-bound and independent. Do not fabricate an assembly, instrument, calibration or HIL run.

## 8. Open questions and uncertainty

- Upstream Zephyr and kernel driver sets are rolling; exact revisions and redistribution rights must be pinned for each imported driver.
- Not every sensor exposes a stable digital bus; analog, timing-sensitive, DMA and proprietary interfaces need separate BSP capabilities.
- Some parts require vendor firmware blobs or restricted SDKs. They must be excluded until redistribution/licensing is resolved.
- Some families have register-compatible variants but different ranges, FIFO semantics, interrupt maps or errata; family grouping requires datasheet evidence.
- No new numeric sample rate, accuracy, noise, latency, power, physiological threshold or battery-life claim is selected here.
- The exact first physical assembly remains unselected; no hardware is procured or powered by this decision.

## 9. Consequences

- The project can grow to a broad multi-vendor ecosystem without promising every possible combination.
- The catalog remains honest: metadata, implementation, build, simulation and physical acceptance are independent.
- Domain logic remains portable and raw-sample oriented; vendor quirks remain in adapters.
- More per-device maintenance, licensing review, conformance work and matrix automation are required.
- Existing physical M4 and scientific M5 gates are unchanged.

## 10. Review

This ADR is proposed for review under Issue #794. It supplements ADR 0028/0029 and does not supersede sensor, transport, power, privacy, safety, evidence or milestone decisions.
