# ADR 0029 — Device integration, optional transports, power safety, and signal processing

- **Status:** ACCEPTED — CONDITIONAL PRODUCT ARCHITECTURE; SECOND-MCU SELECTION NOT YET AUTHORIZED
- **Date:** 2026-12-14
- **Decision Issue:** #612
- **Coordinating Epic:** #611
- **Related product decision:** ADR 0028 / Issue #606
- **Related foundations:** ADR 0006 (raw sensor contracts), ADR 0007 (nRF52840 baseline), ADR 0008 (wire protocol), ADR 0009 (privacy/retention), ADR 0011 (conditional IrDA SIR), ADR 0015 (algorithm acceptance), ADR 0020 (sensor degradation), ADR 0021 (offline recovery), ADR 0022 (power/brownout), ADR 0023 (non-human traces), ADR 0024 (evidence authority), ADR 0027 (preparatory data-rights inventory)
- **Implementation work packages:** #613–#628
- **Milestone boundary:** M4 software work; no change to physical M4 exit gate #81 or M5 entry #82

## 1. Decision question

Define a coherent second-stage architecture for additional MCU/BSP targets, optional BLE and IrDA transports, power and local alert outputs, physical assembly constraints, device identity and firmware updates, PPG/IMU processing, and per-profile resource budgets—without converting component datasheets, simulator behavior, or unmeasured assumptions into physical or clinical claims.

## 2. Current repository evidence

The decision is constrained by the actual repository state:

- The only current firmware target is the software-only Renode nRF52840 DK scaffold. `firmware/src/platform.rs` publishes a simulator profile with GPIO output and **zero sensor descriptors**.
- `firmware/Cargo.toml` pins Rust 1.83 and Embassy nRF 0.8.0. No second-vendor firmware target is currently build-verified.
- `crates/helmet-hal` exposes raw PPG and IMU ports, timestamp/sequence/configuration metadata, explicit availability/fault state, and a deterministic bounded simulator. Drivers do not produce heart-rate, SpO2, fall labels, or alerts.
- `crates/helmet-hal/src/platform.rs` already defines vendor-neutral platform capabilities, board/processor identities, device instances, and fail-closed declarative profile validation.
- `crates/helmet-core/src/power.rs` already defines a hardware-independent power lifecycle. It consumes qualified platform events; it does not sample voltage, choose thresholds, estimate battery runtime, write flash, or control a charger.
- `crates/helmet-hal/src/power_storage.rs` defines two logical recoverable storage slots without inventing flash geometry or atomicity.
- ADR 0008 fixes the application wire contract independently of the physical link. ADR 0011 rejects direct conventional-UART use as a universal IrDA SIR solution and records a conditional nRF52840 timer/GPIOTE/PPI path.
- ADR 0022 explicitly leaves the production battery, charger, regulator, power thresholds, runtime, and physical measurements unresolved.
- ADR 0028 establishes profile, instance, assembly, calibration, evidence, driver-trust, support-maturity, Dashboard, privacy and fleet boundaries.

Accordingly, the current project does **not** have a production MCU/BSP matrix, physical BLE/IrDA link, battery/charger implementation, physical alert actuator, assembled mechanical/optical design, provisioned device identity, signed-update implementation, physiological estimator, or measured resource budget. This ADR defines the contracts and next implementation decisions; it does not claim those features already exist.

## 3. Decision summary

| Area | Decision | Status / boundary |
|---|---|---|
| Second MCU/BSP | Retain nRF52840 as the existing firmware reference; accept STM32U585CI as a second-vendor **compile-only BSP target**. | **Target build verified; production MCU/board not selected yet.** The STM32U585CI chip feature, pinned Embassy HAL, Rust 1.88.0 BSP-only toolchain, locked target build and dependency license audit passed in PR #637. No board/BOM/procurement, installed sensors, HIL or production support is implied. |
| BLE | Optional transport capability, implemented behind the common link interface. | No MCU or radio is required to provide BLE. Security, pairing, privacy, reconnection and bounded queues are part of adapter acceptance. |
| IrDA SIR | Conditional optional transport, enabled only by a profile that declares a compatible controller/transceiver and timing/electrical contract. | Never a universal product dependency. If absent from the accepted profile, record profile-scoped NOT_APPLICABLE; do not claim physical SIR support. |
| Power / charging | Separate battery/charger/fuel-gauge subsystem from MCU power supervision and the domain power lifecycle. | No chemistry, cell, charge current, thresholds, runtime, temperature limit or PMIC is selected. |
| Local alerts | LED, buzzer and haptic are independent optional output adapters with explicit safe-state and fault reporting. | No output is a certified emergency alarm or proof of user perception. No numeric alert policy is set here. |
| Mechanical / optical / electrical | Versioned assembly constraints and profile fields; explicit UNSET values until measured or approved. | No geometry, contact pressure, optical site, rail, impedance, thermal, enclosure or safety value is invented. |
| Identity / firmware update | Per-device identity and key lifecycle; signed, versioned, anti-rollback update with interruption-safe recovery. | A silicon unique ID is an identifier, not a secret or authentication credential. No key, signing service or production trust root is provisioned by this ADR. |
| Signal processing | Raw-preserving, timestamped, quality-aware stages from PPG/IMU acquisition to candidate estimates and local policy. | Synthetic/non-human tests only. Human-data, clinical, physiological-accuracy and confirmed-fall claims remain M5-gated. |
| Resource budgets | Per-profile budgets with evidence class recorded separately for static bounds, host measurements, target measurements, simulation and UNSET. | No CPU, RAM, latency, throughput, energy or thermal number is asserted without an exact profile and reproducible evidence. |

## 4. Second MCU and BSP candidate comparison

### 4.1 Leading candidate: STM32U585CI (STM32U585CIT6 compile-only order-code example)

The ST STM32U585CI product page and DS13086 datasheet document an Arm Cortex-M33 with TrustZone, FPU and DSP, up to 160 MHz, 2 MB Flash and 786 KB SRAM. The family exposes SPI, I2C, USART, DMA, timers, watchdogs, ADC, voltage supervision and low-power modes; ST also lists a hardware unique key (HUK), TRNG and secure firmware facilities. The Embassy STM32 HAL 0.5.0 feature catalogue explicitly lists `stm32u585ci`, and Embassy is dual-licensed MIT OR Apache-2.0. These are source-level feasibility facts, not a successful build or a configured secure-boot implementation.

This is the strongest candidate for a **software-only second-vendor BSP reference** because it is a materially different MCU vendor/family from the existing Nordic target and its documented peripherals cover the project's candidate acquisition and supervision interfaces. It is not a physical board selection and it does not include an integrated BLE radio.

**Toolchain decision:** Cargo resolution for Embassy STM32 0.5.0 selected transitive packages including `heapless 0.9.4` (Rust 1.88 MSRV) and `embedded-storage 0.3.2` (Rust 1.87 MSRV). The existing nRF firmware remains on Rust 1.83.0. Rather than silently upgrading the whole firmware, the second-vendor BSP is isolated on a separately pinned Rust 1.88.0 toolchain. This is a scoped build-toolchain split, not a global toolchain change.

**Build result:** PR #637's exact-head T1 run #49211651696 built commit `829965ec443383f9b42cebf6319112450d5748ae` with `embassy-stm32 0.5.0`, feature `stm32u585ci`, and target `thumbv8m.main-none-eabihf`. Target check and clippy passed, the host profile-validation tests passed (3/3), and the dependency license allowlist passed. The committed standalone Cargo.lock pins the resolved graph. The BSP is therefore accepted as **TARGET_BUILD_VERIFIED** at the chip/compile-only level.

The order code `STM32U585CIT6` is a package-specific comparison reference only; it is not a selected BOM or procurement instruction. The build result does not verify a carrier board, pin routing, electrical behavior, power/charging, sensors, BLE/IrDA, calibration, physical assembly, HIL, safety or clinical performance. Physical status remains UNVERIFIED; the remaining M4 acceptance gates are unchanged.

### 4.2 Alternatives

| Candidate | Advantages | Reasons not selected now |
|---|---|---|
| ESP32-S3 | Espressif documents dual Xtensa LX7 cores, Wi-Fi, Bluetooth LE, peripherals and security hardware. It offers integrated radio options. | Adds Wi-Fi/RF, power, network-security and software-stack scope to a platform whose default is local-first. This ADR has no exact pinned Rust HAL/toolchain, peripheral conformance and licensing build proof for it. Keep as a future candidate, not an accepted BSP. |
| STM32WB/WBA | ST documents integrated BLE controllers/stacks and a separate network-core architecture on relevant variants. | The BLE stack delivery, radio-core coordination, exact part and Rust integration require a separate target-specific review. It does not replace the non-radio STM32U5 candidate without a proven HAL/build and licensing assessment. |
| nRF52840 | Existing Embassy target and simulator scaffold; established initial firmware baseline. | Retained as the current reference, not counted as the second-vendor implementation. |

No candidate is a universal MCU requirement. Each target must publish its own capabilities and build evidence. Different MCUs may have different feature sets; the common profile resolver must reject a requested capability that the selected target does not provide.

## 5. Transport architecture

### 5.1 Common link boundary

All transports implement one project-owned link contract. The application protocol remains ADR 0008 and is independent of BLE, IrDA, USB, wired UART or any future physical link.

The adapter contract must expose:

- bounded frame or byte-stream input/output, with a documented framing mode;
- maximum frame/queue sizes and backpressure behavior;
- monotonic ordering and explicit sequence gaps;
- link state, timeout, reset and recovery events;
- authentication/integrity result and peer/device identity binding;
- cancellation and shutdown behavior;
- explicit error classes rather than silent truncation or stale replay.

A byte-stream adapter must establish complete frame boundaries before passing a message to the ADR 0008 codec. A packet transport must reject a packet that exceeds the protocol maximum. No transport may silently redefine the protocol bytes, replay window, key epoch, or AEAD semantics.

### 5.2 BLE is optional

BLE is a profile capability, not a universal product requirement. A profile may provide an integrated BLE radio, a separate radio/coprocessor, or no BLE at all. The implementation must keep the BLE controller/host integration inside the transport adapter and preserve the common protocol and device identity boundary.

Before a BLE profile can be marked compatible, its implementation must document and test:

- supported central/peripheral roles and concurrent connection limits;
- pairing/bonding policy, authenticated encryption and key lifecycle;
- device privacy/address rotation and identity re-binding;
- GATT service/characteristic versioning and maximum payload behavior;
- MTU/data-length negotiation, fragmentation/reassembly bounds and timeout behavior;
- connection loss, reconnect, duplicate delivery, ordering and queue backpressure;
- radio duty cycle and measured energy for the exact target/profile;
- downgrade, unauthenticated access, cross-device binding and replay failure cases.

BLE connection or pairing is not itself proof of application-layer authorization. The wire-protocol authentication requirements remain mandatory. No raw physiological data is enabled by adding a BLE transport.

### 5.3 IrDA SIR is conditional

IrDA SIR is only present when the selected profile explicitly includes a compatible optical transceiver, controller implementation, electrical interface and mechanical alignment. The nRF52840/TFBS4711 path in ADR 0011 is a candidate-specific conditional design, not a general UART rule. The STM32U585CI product documentation lists USART IrDA capability, but that does not prove a compatible external transceiver, pulse timing, pin electrical levels, optical geometry, range, BER or physical link.

The adapter must pass timing, pulse-width, clock-tolerance, polarity, idle-state, half-duplex, collision/turnaround, framing, error recovery and optical alignment checks for the exact assembly. If the accepted profile does not include IrDA, record NOT_APPLICABLE for that profile. Do not block unrelated BLE/wired/software work on IrDA selection.

## 6. Power, charging and brownout responsibilities

Keep four responsibilities separate:

1. **Cell/pack and protection:** cell chemistry, pack topology, protection, temperature sensing, connector and enclosure constraints.
2. **Charger and power path:** charge profile, current/voltage limits, termination, input power, load sharing, thermal behavior and fault reporting.
3. **Regulation and load switching:** regulated rails, sequencing, isolation, inrush, transient response and per-component enable/disable.
4. **MCU supervision and domain lifecycle:** BOR/PVD/POF events, reset cause, safe-state transition, bounded persistent recovery and session boundaries.

The MCU's BOR/PVD is not a charger, fuel gauge, battery-protection circuit or validated battery estimator. For example, ST documents STM32U585CI BOR/PVD supervision and voltage-domain monitoring; those capabilities can signal a supply condition but do not determine battery state-of-charge or authorize a charging circuit.

Reuse the existing `PowerLifecycle` and `PowerStorage` contracts. A platform adapter translates qualified hardware events into domain events. The power manager may shed optional work and block persistent writes on power-fail warning. It must not attempt a final flash flush after a hardware warning that forbids writes. Recovery must validate journal records and start a new session boundary after interruption.

All of the following remain UNSET until an exact cell, charger, regulator, board and assembly are identified and reviewed: chemistry, series/parallel topology, capacity, charge voltage/current, discharge cutoff, PVD/BOR policy, pack protection thresholds, rail tolerances, peak load, brownout margin, thermal limits, charge temperature, runtime and full-shift energy budget. Datasheet typical currents are not product measurements.

## 7. Local alert outputs and safe-state behavior

LED, buzzer and haptic are separate optional output roles. The application emits a bounded, typed alert intent; each adapter maps that intent to its declared physical output capabilities. Do not put GPIO pins, PWM channels, polarity, drive current or vibration frequency in domain policy.

Required semantics:

- output defaults to the hardware-defined safe inactive state during reset, profile mismatch, untrusted configuration and firmware update;
- active alert state is not cleared by network loss, telemetry failure, dashboard acknowledgement or transport reconnect;
- output activation/deactivation is bounded and idempotent;
- output failure, disconnect, overcurrent indication or driver timeout is reported as an operational fault;
- a missing optional output is shown as unavailable, not silently simulated;
- no output adapter claims that a person perceived the alert;
- no output is described as an emergency dispatch, certified alarm or safety function without a separate product safety assessment and evidence.

Electrical polarity, load type, current, voltage, thermal limits, actuator mounting and audible/vibration limits remain profile-specific UNSET values until design review and physical measurement.

## 8. Mechanical, optical and electrical assembly contract

A profile and assembly manifest must distinguish declared design constraints from inspected/observed measurements. At minimum, the design contract must identify:

- board outline, mounting datum, keep-out and connector orientation;
- component package/footprint, revision, assembly/lot and approved substitution rule;
- optical emitter/photodiode geometry, window material, shielding, ambient-light path, surface/contact assumptions and serviceability;
- sensor-to-surface mechanical coupling, orientation, fastening, strain relief and cable routing;
- rail names, nominal/tolerance ranges, sequencing, peak/transient load, return path and decoupling requirements;
- logic voltage domains, level translation, pull-ups, bus loading, isolation and back-power paths;
- thermal path, accessible surfaces, enclosure/environmental exposure and cleaning constraints;
- RF/optical keep-out and antenna/transceiver placement where applicable.

The schema may contain UNSET values for a draft. A profile cannot reach CAPABILITY_COMPATIBLE or an activation-ready state when a required constraint is missing or conflicting. A design profile is not an assembled-device identity. Only physical inspection and the applicable evidence procedure can populate assembly facts or promote the exact assembly to PHYSICALLY_VERIFIED.

No mechanical dimensions, optical contact location, contact pressure, eye-safety result, ingress rating, temperature, voltage margin, isolation distance or PPE/safety certification is selected by this ADR.

## 9. Device identity, trust and firmware update lifecycle

A device identifier is a stable pseudonymous lookup key, not a secret. A silicon unique ID may help distinguish hardware, but it is not proof of possession, authenticity or authorization. The system must support a separately provisioned per-device credential/key and a revocation/replacement lifecycle.

Required lifecycle boundaries:

- **Manufacture/provisioning:** bind the device to an immutable profile revision and a per-device identity record; provision unique credentials using a reviewed, auditable process. Never commit production keys or shared fleet secrets.
- **Boot trust:** verify the firmware image/manifest and its signing identity before activation where the target supports a trusted boot chain. Report targets that cannot provide the required trust capability as such; do not emulate it in software.
- **Update admission:** verify target compatibility, signature, version, anti-rollback policy, image bounds and available storage before staging.
- **Staging/activation:** use an atomic or recoverable strategy supported by the exact flash layout; preserve the previous known-good image when the target supports it.
- **Power-loss recovery:** interrupted download/program/activation must leave a bootable known-good state or a clearly reported recovery mode; never report success before post-boot identity/version read-back.
- **Rotation/revocation:** support credential replacement and decommissioning; prevent a revoked device from reconnecting as an authorized peer.
- **Audit:** record actor, device/profile revision, old/new firmware versions, manifest digest, result and correlation ID without exposing secrets.

Anti-rollback counters, secure boot, TrustZone, hardware key storage, dual-bank flash and update slot strategy are target-specific capabilities. They must be represented in the profile and conformance matrix, not assumed for every MCU.

## 10. Signal-processing architecture and evidence boundary

### 10.1 Processing stages

The data path is explicitly staged:

1. **Acquisition:** raw PPG/IMU observations with device instance, monotonic timestamp, sequence, active configuration, source units and driver fault metadata.
2. **Integrity and time alignment:** reject stale, duplicated, reordered, malformed, saturated or cross-session observations; preserve source clock identity and estimated alignment uncertainty.
3. **Signal quality:** compute signal/transport quality and validity metadata before producing estimates. Quality is not a physiological diagnosis.
4. **Preprocessing:** bounded filters, baseline/motion handling and unit conversion; preserve raw input and configuration/calibration provenance.
5. **Candidate estimators:** HR and SpO2 outputs are estimates with uncertainty and explicit validity limits. A missing or low-quality input yields unavailable/invalid, never a plausible default.
6. **Motion/fall candidate:** IMU-based motion and fall-candidate evidence remains distinct from a confirmed fall or emergency.
7. **Multimodal fusion:** combine only time-aligned, valid observations with known quality; expose which modalities were missing/degraded and why.
8. **Local alert policy:** deterministic, network-independent mapping from accepted domain events to alert intents. No transport or dashboard acknowledgement clears an active condition.

Drivers remain raw and vendor-specific. Algorithms consume the project-owned role contracts. Candidate outputs must include algorithm/configuration version, source profile/driver versions, calibration reference, input window, quality, uncertainty and rejection reason.

### 10.2 Validation and scientific boundaries

Software tests use synthetic, generated or explicitly non-human fixtures. Required coverage includes deterministic replay, malformed data, timestamp discontinuity, FIFO overrun, missing/stale channels, saturation, sensor replacement, configuration change, calibration mismatch, motion artefact, dropped/duplicated frames, cross-device isolation and power/session interruption.

Synthetic tests prove implementation behavior against their synthetic oracle; they do not prove physiological accuracy, skin-tone robustness, helmet placement performance, fall sensitivity/specificity, clinical validity or worker safety. Any human-data or confirmatory scientific experiment remains downstream of M5 entry #82, applicable ethics/data-rights determinations #83, preregistration #84, and the evidence/experiment gates #86–#88.

## 11. Per-profile resource and energy budget evidence

Every profile/build combination must publish a versioned budget record with at least:

- flash image, bootloader, update-slot and persistent-storage consumption;
- static RAM, stack, heap (if any), DMA buffers, queues and worst-case simultaneous sample buffering;
- CPU utilization or execution-time bounds for acquisition, signal processing, encryption, transport and recovery;
- sample/interrupt rate, bus utilization, FIFO drain deadlines and worst-case burst;
- end-to-end data/alert latency and queue/backpressure limits;
- radio/transport duty cycle and measured energy per defined workload;
- sleep/idle/active/peak current, conversion losses and brownout margin;
- thermal and enclosure constraints where applicable.

Every value carries an evidence class:

- **STATIC_BOUND:** derived from source/configuration and a stated analysis method; not a measured runtime result.
- **HOST_MEASURED:** measured on a named host with reproducible workload and toolchain; not a target measurement.
- **TARGET_MEASURED:** measured on the exact identified target with named instruments, calibration and procedure.
- **SIMULATED:** measured/observed in a named simulator model; not physical evidence.
- **UNSET:** no defensible value is available.

A report must state target/profile revision, source SHA, toolchain, build flags, workload, measurement method, instrument identity/calibration, sample count and uncertainty where relevant. Do not merge HOST_MEASURED, TARGET_MEASURED and SIMULATED into one "verified" status. A profile fails activation when a required hard budget is unknown or exceeded; the hard budget values themselves remain UNSET until the product requirements and physical design establish them.

## 12. Mapping to implementation work

| Issue | Required deliverable from this ADR |
|---:|---|
| #613 | Second-vendor MCU/BSP reference target; STM32U585CI is a candidate only until exact toolchain/HAL/peripheral/license build proof passes. |
| #614 | Optional BLE link adapter, capability declaration, pairing/security/identity, bounded GATT transport and failure tests. |
| #615 | Conditional IrDA SIR adapter; exact profile applicability, pulse/timing/electrical and framing conformance. |
| #616 | Profile-driven battery/power manager and external charger/fuel-gauge interfaces; reuse domain lifecycle and keep physical limits UNSET. |
| #617 | Safe local LED/buzzer/haptic output adapters and fault/safe-state behavior. |
| #618 | Mechanical, optical and electrical assembly contract with explicit UNSET fields and review gates. |
| #619 | Per-device identity provisioning, credential lifecycle, revocation and audit. |
| #620 | Signed firmware update, anti-rollback, staged activation and interruption-safe recovery. |
| #621 | Profile-specific reproducible firmware builds and immutable build artifacts. |
| #622 | PPG quality and preprocessing with raw-data provenance. |
| #623 | HR candidate estimator with uncertainty and validity limits. |
| #624 | SpO2 candidate estimator with explicit validity limits and no clinical claim. |
| #625 | IMU motion/fall-candidate detector, not confirmed-fall classification. |
| #626 | Multisensor fusion and deterministic local alert policy, independent of network. |
| #627 | Per-profile static/host/target/simulation resource and energy budgets. |
| #628 | Accessible/localized Dashboard workflows, including Persian RTL and stable semantics. |

These software tasks are grouped under Epic #611 and must preserve the separate parent hierarchy from Epic #580. They do not become prerequisites of physical M4 acceptance merely because they share milestone M4.

## 13. Gate preservation

This ADR does not close, replace, weaken or re-order:

- **#80:** exact physical assembly identity, controlled design records and calibrated lab availability;
- **#195:** instrumented physical power/brownout/charging/storage/recovery acceptance;
- **#196:** profile-scoped IrDA SIR acceptance only if IrDA is selected, otherwise a documented NOT_APPLICABLE disposition;
- **#81:** canonical M4 physical reconciliation after all required physical evidence;
- **#82 onward:** M5 entry, ethics/data-rights, preregistration, experiments, publication and final evidence gate.

The simulator, host tests, target compile and documentation are software/build evidence only. They cannot be used to satisfy a physical or scientific acceptance gate.

## 14. Alternatives rejected

- **One mandatory MCU or vendor:** rejected; it would contradict ADR 0028's mixed-vendor profile architecture.
- **BLE required on every profile:** rejected; radio, antenna, security and energy costs vary, and wired/optical profiles remain valid.
- **IrDA required on every profile:** rejected; the controller/transceiver and optical alignment are profile-specific.
- **MCU BOR/PVD as a complete battery manager:** rejected; it cannot replace cell protection, charger, power-path, fuel gauge or board-level measurement.
- **Drivers calculate physiological values:** rejected; drivers must preserve raw observations and fault semantics.
- **A single scalar "support level" or budget pass:** rejected; support and budget evidence are multidimensional and provenance-bound.
- **Simulator or host test proves physical/clinical performance:** rejected by ADR 0024 and the M5 evidence contract.
- **Arbitrary runtime executable driver plugins:** rejected; drivers remain statically linked or explicitly build-time selected, allowlisted and version-pinned.

## 15. Explicit unresolved values

The following remain UNSET: production MCU/board/BOM, second MCU acceptance pending #613, exact chip/package/board assembly, sensor placement, optical geometry and contact, mechanical dimensions, connector, bus/pin mapping, clock tree, rails and tolerances, battery chemistry/capacity, charger/fuel gauge, protection and charge thresholds, current/thermal limits, sampling rates, LED settings, filters, calibration procedures, BLE radio/module/antenna/security provisioning, IrDA transceiver and optical geometry, firmware signing root, secure boot/update slot design, numeric resource budgets, latency targets, and all physiological/clinical thresholds.

Any later selection must identify its source revision, target/profile scope, implementation evidence, physical consequences and dependent evidence invalidation.

## 16. Sources

Official vendor and project sources used for this decision:

1. STMicroelectronics, **STM32U585CI product page and DS13086 datasheet**, July 2024: https://www.st.com/resource/en/datasheet/stm32u585ci.pdf
2. STMicroelectronics, **STM32U585CI product page**: https://www.st.com/en/microcontrollers-microprocessors/stm32u585ci.html
3. Embassy, **embassy-stm32 0.5.0 chip feature for STM32U585CI**: https://docs.rs/crate/embassy-stm32/0.5.0/features
4. Embassy, **source repository and MIT OR Apache-2.0 license declaration**: https://github.com/embassy-rs/embassy\n5. Embassy, **0.5.0 feature catalogue listing `stm32u585ci`**: https://docs.rs/crate/embassy-stm32/0.5.0/features
6. Espressif, **ESP32-S3 product overview**: https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32s3/product-overview.html
7. STMicroelectronics, **PM0271 Rev. 19 — BLE stack programming guidelines for STM32WB/STM32WBA**, March 2026: https://www.st.com/resource/en/programming_manual/dm00716581-stm32wb-ble-stack-programming-guidelines-stmicroelectronics.pdf
8. Analog Devices, **MAX86140/MAX86141 Data Sheet Rev. 5**, 24 August 2023: https://www.analog.com/media/en/technical-documentation/data-sheets/max86140-max86141.pdf
9. Nordic Semiconductor, **nRF52840 Product Specification**: https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/power.html
10. Vishay, **TFBS4711 IrDA SIR transceiver datasheet Rev. 3.9**: https://www.vishay.com/docs/82633/tfbs4711.pdf
11. Repository decisions: [ADR 0008](0008-protocol-wire-contract.md), [ADR 0011](0011-irda-sir-controller.md), [ADR 0022](0022-power-and-brownout-lifecycle.md), [ADR 0024](0024-milestone-acceptance-and-evidence-authority.md), [ADR 0028](0028-universal-hardware-platform-and-fleet-operations.md).

## 17. Review and supersession

This ADR records the architecture boundary and candidate comparison. It does not supersede ADR 0007, select a production MCU, or declare STM32U585CI supported. If #613's exact build and licensing evidence passes, record the accepted compile-only target and pinned dependency/toolchain in a follow-up ADR amendment or a new decision record before promoting its support maturity. If the build fails, retain the explicit failure and compare alternatives without silently changing the project toolchain.


## Subsequent firmware toolchain update — 2026-12-21

The earlier statement that the existing nRF firmware remains on Rust 1.83.0 is superseded by PR #1107. The firmware dependency graph now requires Rust 1.88.0, and the repository uses that shared toolchain for both nRF52840 and STM32U585CI compile targets. The STM32 profile remains compile-only; this toolchain consolidation does not change its physical-support status.
