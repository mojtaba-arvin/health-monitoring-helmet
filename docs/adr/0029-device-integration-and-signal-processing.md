# ADR 0029 — Second-vendor MCU reference, device integration, and signal-processing boundaries

- **Status:** ACCEPTED — SECOND-VENDOR COMPILE-ONLY REFERENCE; PRODUCTION HARDWARE AND PHYSICAL SUPPORT UNSELECTED
- **Date:** 2026-12-14
- **Decision Issue:** #612
- **Coordinating Epic:** #611
- **Related architecture:** ADR 0028 (universal hardware profiles and fleet operations)
- **Related decisions:** ADR 0006 (sensor contracts), ADR 0007 (initial nRF52840 baseline), ADR 0008 (wire protocol), ADR 0009 (privacy/retention), ADR 0011 (conditional IrDA SIR), ADR 0012 (unfrozen alert thresholds), ADR 0020 (sensor degradation), ADR 0021 (offline delivery), ADR 0022 (power/brownout), ADR 0024 (milestone/evidence authority), ADR 0027 (preparatory data-rights inventory)
- **Milestone mapping:** M4 software architecture and implementation; independent of physical M4 exit gate #81 and M5 scientific acceptance
- **Implementation map:** Issues #613–#628

## 1. Decision question

How do we demonstrate that the hardware-neutral architecture is genuinely independent of Nordic while defining the missing integration boundaries for transports, power, local outputs, mechanical assembly, device identity, firmware lifecycle, signal processing, resource budgets and operator usability?

The decision must expand the project without turning a reference MCU, a sensor candidate, a simulator model, or a software estimator into a production hardware or medical-support claim.

## 2. Current evidence and limitations

The current repository has these verified foundations:

- The helmet-hal crate defines project-owned raw PPG and IMU ports, timestamp/sequence/configuration metadata, explicit input status and a deterministic simulator backend.
- The platform module defines vendor-neutral board/processor/device profiles, capability sets and fail-closed profile validation.
- Firmware currently contains a software-only Embassy nRF52840/Renode scaffold. Its only declared simulator capability is GPIO output; the simulator profile contains no installed sensor descriptors.
- The nRF52840 selection in ADR 0007 is the initial MCU-family baseline. PCA10056 is a laboratory reference board only; no final helmet PCB, assembly, exact sensor-to-pin map or physical support is selected.
- ADR 0011 rejects direct ordinary-UART wiring to TFBS4711 as an IrDA SIR implementation. Its nRF52840 prototype path uses TIMER/GPIOTE/PPI pulse generation/capture; it remains conditional and physically unverified.
- ADR 0022 leaves the battery, charger, regulator, power supervisor, numeric thresholds and runtime claims unselected. The software power lifecycle is not a battery safety or charging implementation.
- ADR 0012 deliberately leaves physiological and alert thresholds unset. The repository has no accepted clinical estimator, human-data validation or medical claim.
- The local Dashboard is a local-first operator interface for minimized operational status and read-only replay. It is not yet a complete profile builder, fleet console, calibration manager or remote operations product.

These boundaries are requirements, not gaps to hide. Every new capability must report its actual maturity independently.

## 3. Source-backed second-vendor MCU reference decision

### 3.1 Selected compile-only reference

Select **STMicroelectronics STM32U585CI**, with **STM32U585CIT6 (LQFP48)** as the named order-code reference for the second-vendor BSP implementation in Issue #613.

This is a software portability target, not a production MCU/BOM decision, procurement request, selected helmet board, or proof of physical support.

Source-backed reasons:

- ST identifies the STM32U585 as a 160 MHz Arm Cortex-M33 device with FPU/DSP and TrustZone, 2 MiB Flash and 786 KiB SRAM.
- The STM32U585 family exposes a broad peripheral set relevant to the platform abstraction: SPI, I²C, USART/UART, timers, DMA, ADC, watchdog and low-power modes. The exact STM32U585CI package-specific peripheral/pin availability must be checked against the exact datasheet tables and alternate-function mapping before a board profile is written.
- ST describes hardware security primitives including TrustZone, a hardware unique key, true random number generator, cryptographic accelerators, secure firmware installation and secure firmware upgrade support. These are silicon capabilities; they do not prove that this repository has configured a secure boot chain or achieved a security certification.
- ST lists the LQFP48 STM32U585CIT6 order code as active and in volume production. This is a manufacturer status, not a distributor stock check or procurement authorization.
- Embassy STM32 HAL **0.5.0** explicitly publishes the stm32u585ci chip feature. Its feature documentation also exposes time-driver and TrustZone-related features. This gives the repository a concrete Rust HAL path rather than relying on a hypothetical vendor abstraction.

Primary sources:

- ST STM32U585CI product page and order-code/package information: https://www.st.com/en/microcontrollers-microprocessors/stm32u585ci.html
- ST STM32U585CI datasheet: https://www.st.com/resource/en/datasheet/stm32u585ci.pdf
- Embassy STM32 HAL 0.5.0 chip feature list: https://docs.rs/crate/embassy-stm32/0.5.0/features
- Embassy STM32 HAL 0.5.0 crate and dependency metadata: https://docs.rs/crate/embassy-stm32/0.5.0
- Chip-specific Embassy documentation: https://docs.embassy.dev/embassy-stm32/0.5.0/stm32u585ci/
- Existing nRF52840 baseline and its source/errata constraints: ADR 0007.

### 3.2 Why this is a reference target, not a production choice

The STM32U585CI differs materially from the nRF52840:

| Dimension | nRF52840 baseline | STM32U585CI reference |
|---|---|---|
| Vendor | Nordic Semiconductor | STMicroelectronics |
| Core | Cortex-M4F, 64 MHz | Cortex-M33, up to 160 MHz, FPU/DSP/TrustZone |
| On-chip memory | 1 MiB Flash / 256 KiB RAM | 2 MiB Flash / 786 KiB SRAM |
| Radio | Integrated 2.4 GHz radio | No integrated BLE radio |
| Security architecture | CryptoCell and device-specific capabilities | TrustZone, HUK, TRNG and secure firmware facilities |
| Rust HAL path | embassy-nrf | embassy-stm32 |
| Current project support | Initial simulator firmware scaffold | Planned compile-only BSP; not implemented yet |

The STM32U585CI has more compute and memory than the initial nRF52840 baseline. It is therefore useful to prove vendor separation and a different Cortex-M/peripheral HAL, but it does **not** prove that the architecture fits every smaller or lower-power MCU. Resource and energy budgets must remain profile-specific.

The selected Embassy STM32 0.5.0 documentation confirms a chip feature, not successful compilation with this repository's pinned Rust 1.83 toolchain or exact dependency lock. Issue #613 must prove the locked build. If the crate's effective MSRV or dependency graph is incompatible, record the exact failure and propose a separately reviewed toolchain/dependency change; do not silently upgrade the whole firmware workspace.

No STM32 development board is selected. The compile-only target must not invent a board pinout, oscillator, clock tree, memory layout, external flash, radio, sensor or power rail.

## 4. Architecture decisions

### 4.1 MCU/BSP and driver isolation

- Keep nRF52840 as the initial baseline; add STM32U585CI as a second-vendor reference target.
- Each MCU family receives a separate BSP/platform crate. Vendor SDK, PAC, register and peripheral types remain inside that BSP or a device driver.
- helmet-core, project-owned role contracts, application state machines and the wire protocol must not import Nordic or ST types.
- A profile declares capabilities and requirements; it does not infer a capability from a marketing family name.
- A second target is TARGET_BUILD_VERIFIED only after a locked compile and profile-validation suite pass. It remains physically unverified until a real board and exact assembly pass the applicable procedures.

### 4.2 Transport is optional and separate from the application protocol

- ADR 0008 remains the application wire-protocol authority. The protocol does not depend on BLE, IrDA, USB, UART, SPI or a vendor radio.
- BLE is an optional transport profile. An MCU with an integrated radio may use it; an MCU without a radio, including STM32U585CI, may use a separately declared external radio module over a supported bus. No BLE module, antenna, stack, role, pairing mode or RF performance is selected by this ADR.
- BLE adapter responsibilities include framing/fragmentation, bounded queues, backpressure, connection/reconnect state, authentication hooks, sequence/gap semantics, timeout and fault reporting. A link loss must not clear an active local alert.
- IrDA SIR remains conditional. For the current nRF52840/TFBS4711 candidate, ADR 0011's TIMER/GPIOTE/PPI pulse engine remains the preferred prototype path; ordinary UART bytes must not be wired directly to the transceiver and called SIR.
- STM32U585 family documentation lists USART IrDA capability, but this does not automatically replace ADR 0011. A profile may expose a hardware IrDA controller only after exact peripheral, pin-mux, transceiver timing and fault semantics are verified. Issue #196 remains the separate physical optical-link HIL gate.
- No transport is mandatory for every hardware profile. Unsupported or absent links are reported as unavailable.

### 4.3 Power, charging and energy lifecycle

- Keep power lifecycle contracts vendor-neutral and separate from concrete charger, fuel-gauge, regulator and supervisor drivers.
- Required conceptual roles are PowerRail, BatteryGauge, Charger, BrownoutSupervisor and PowerBudget; individual profiles may omit roles only when the product configuration does not require them.
- Model rail availability, charging state, battery telemetry quality, brownout, shutdown, restart, sensor power sequencing and recovery as typed states/events.
- Unknown chemistry, voltage/current limits, charge profile, thresholds, peak load, battery capacity, runtime, thermal limits and rail sequencing remain UNSET until a source-backed design and measured profile exist.
- Preserve ADR 0022: brownout is expected; persistence must be interruption-safe; firmware must not rely on a last-second flash write after power-fail warning.
- Software state-machine tests do not satisfy physical battery, charger, regulator or brownout acceptance in #195/#80.

### 4.4 Local alert outputs

- Alert intent is separate from physical output devices.
- Optional output roles include LED, buzzer/sounder and haptic actuator. Profiles declare which outputs exist and their driver/capability revisions.
- Outputs require explicit safe startup state, fault reporting, bounded actuation and power-budget integration. Missing output hardware is not silently emulated.
- Network loss must not clear local alert intent.
- Acoustic level, vibration acceleration, duty cycle, thermal limits and human-perception claims require exact component data and physical verification. No medical or certified safety alert claim is made.

### 4.5 Mechanical, optical and electrical assembly contract

A profile is not physically compatible merely because its buses match. The assembly record must separately bind:

- board/MCU/component identities and revisions;
- connector, pin, logic-level, rail and sequencing facts;
- sensor orientation, optical window, LED/photodiode geometry and contact interface;
- cable routing, strain relief, retention, mounting and replaceable subassemblies;
- thermal path, moisture/ingress exposure, impact constraints and enclosure materials;
- calibration dependencies and evidence invalidation rules.

Unknown dimensions, pressure, optical spacing, material, mass, ingress rating, impact limits and fit/comfort values remain UNSET. No fit, impact protection, ingress, occupational safety or PPE conformity claim follows from a schema or CAD placeholder. Physical assembly identity and evidence remain under #80 and the relevant HIL gates.

### 4.6 Device identity, trust and firmware lifecycle

- A device instance is distinct from a reusable hardware profile and an inspected physical assembly.
- Device identity is provisioned through a provider interface. Secret keys never belong in a public profile, Dashboard local storage, URL, log, telemetry export or ordinary issue body.
- Hardware-backed key storage, secure boot, attestation, anti-rollback and dual-bank update are optional profile capabilities, not universal assumptions.
- Firmware artifacts bind source SHA, target profile/MCU, bootloader compatibility, driver set, toolchain, configuration, signature/key ID, SBOM and provenance.
- An update is accepted only after signature/hash/target/version checks; an interrupted update must recover to a known-good state where the target boot architecture supports it.
- ST's HUK/TRNG/TrustZone/SFI features are hardware primitives, not proof that the project has correctly implemented or audited secure boot, key management or firmware update.

### 4.7 Signal-processing and alert pipeline

Use a staged, traceable pipeline:

raw acquisition → sample validity/quality → preprocessing → candidate estimator → multimodal fusion → local alert policy

- Raw PPG/IMU observations remain immutable and traceable to device, profile, calibration, configuration, timestamp, sequence and firmware/driver version.
- PPG quality and preprocessing run before HR or SpO2 estimation. Saturation, clipping, missing data, motion corruption, stale timestamps and unsupported optical channels produce explicit invalid/unavailable states.
- HR and SpO2 outputs are versioned candidate estimates with units, confidence/uncertainty, source window, calibration/configuration and unavailable reason.
- SpO2 is not emitted unless the profile declares the required optical channels/wavelengths and a valid calibration/configuration reference.
- IMU processing produces a **fall candidate**, not a confirmed fall or diagnosis. It requires valid range, units, coordinate frame, mounting metadata and source window.
- Fusion preserves modality disagreement, time skew, confidence and source provenance. It must not turn missing data into a normal result.
- All software fixtures in M4 are synthetic or otherwise explicitly non-human and rights-cleared. Human data, confirmatory performance, thresholds, sensitivity/specificity and clinical claims remain behind M5 entry, ethics/data-rights and preregistration gates.
- ADR 0012's numerical thresholds remain unset. No new default physiological threshold is introduced here.

### 4.8 Dashboard and fleet operations

The Dashboard roadmap is one coherent operator surface with separate permission boundaries for:

- hardware profile builder, validation errors and compatibility/support maturity;
- device enrollment, inventory, profile/firmware version and lifecycle;
- live operational telemetry, freshness, sequence gaps and link/power state;
- diagnostics, fault history, replay and maintenance actions;
- calibration artifact binding and expiry/invalidity;
- configuration rollout, canary, rollback and audit;
- fleet reporting, export and data-retention controls;
- keyboard/screen-reader accessibility, non-color status cues, English/Persian localization and right-to-left layout.

The current local-first Gateway remains the trust boundary. Remote deployment is not enabled by this ADR; it remains governed by Issue #601 and its authentication, TLS, tenant isolation, audit, backup and recovery acceptance.

### 4.9 Resource and evidence budgets

Every profile must eventually declare or explicitly leave unknown:

- CPU/core and clock assumptions;
- Flash, RAM, stack, DMA and queue bounds;
- acquisition rate, timing/latency and interrupt load;
- power rails, peak/average current and energy model;
- radio/transport duty cycle and storage capacity.

Each value is labeled STATIC_BOUND, ESTIMATE, SIMULATED, MEASURED or UNSET with source and configuration provenance. Simulated energy is not battery-life evidence; compile-time memory size is not measured peak stack; host timing is not target WCET.

## 5. Implementation map

| Issue | Deliverable | Completion evidence |
|---:|---|---|
| #613 | STM32U585CI second-vendor BSP | Locked thumbv8m.main-none-eabihf build, profile validation and no vendor leakage into core |
| #614 | Optional BLE adapter | Host conformance, framing/reconnect/fault/security-state tests; no RF claim |
| #615 | Conditional IrDA SIR adapter | Pulse/framing/fault tests; #196 remains physical HIL |
| #616 | Power manager | Deterministic state machine, brownout/recovery tests; #195 remains physical |
| #617 | Local alert outputs | Safe-state/output-fault/offline tests; no acoustic/vibration claim |
| #618 | Mechanical/optical/electrical assembly contract | Schema and traceability tests; physical values remain UNSET until inspected |
| #619 | Per-device identity and key lifecycle | Secret-leak, rotation, revocation and authorization tests |
| #620 | Signed firmware update and rollback | Signature, wrong-target, downgrade, replay and power-loss tests |
| #621 | Profile-specific build matrix and artifacts | Reproducible target builds, SBOM and provenance validation |
| #622 | PPG quality/preprocessing | Synthetic signal and invalidity tests; raw provenance preserved |
| #623 | HR candidate estimator | Synthetic references, uncertainty and unavailable-state tests |
| #624 | SpO2 candidate estimator | Required-channel/calibration checks and synthetic reference tests |
| #625 | IMU motion/fall candidate | Synthetic traces and explicit candidate-only semantics |
| #626 | Multimodal fusion/local alert policy | Deterministic disagreement, staleness and offline behavior tests |
| #627 | Per-profile resource budgets | Static/estimated/simulated/measured separation and deterministic bounds |
| #628 | Dashboard accessibility/localization | Keyboard, screen-reader, contrast, locale and RTL tests |

These Issues are separate from physical acceptance tasks #80/#195/#196/#81 and M5 tasks #82–#88. Software dependencies must not make procurement, physical possession or human-data approvals prerequisites for hardware-neutral implementation.

## 6. Rejected alternatives

1. **One fixed production BOM:** rejected because it couples every user to one sensor/MCU/board and confuses a candidate kit with product support.
2. **Claim plug-and-play for arbitrary hardware:** rejected because drivers, pin maps, voltage, timing, power, calibration, mechanics and evidence differ.
3. **Put vendor SDK types in helmet-core:** rejected because it destroys independent BSP/driver replacement and testability.
4. **Require BLE on every MCU:** rejected because the application protocol is transport-independent and a profile may use an external radio or another link.
5. **Connect TFBS4711 directly to ordinary UART:** rejected by ADR 0011; the physical SIR pulse contract must be implemented.
6. **Hard-code battery limits or runtime:** rejected because no exact cell/power path/measurement exists.
7. **Emit HR/SpO2/fall labels from unqualified data:** rejected because data quality, calibration, uncertainty and M5 validation are not established.
8. **Treat Renode/host tests as physical support:** rejected by ADR 0024 and the M4 evidence authority.

## 7. Consequences and unresolved decisions

Accepted now:

- STM32U585CI/STM32U585CIT6 is the second-vendor compile-only reference target.
- embassy-stm32 0.5.0 is the first HAL candidate because the exact stm32u585ci feature is documented; Issue #613 must prove the locked build and toolchain compatibility.
- Device profiles, optional transports, power/output roles, identity/update capabilities, signal-processing stages and resource evidence use explicit project-owned contracts.
- Synthetic/non-human fixtures are the only M4 signal-processing test data.

Still unresolved and must not be guessed:

- actual STM32 board, clock tree, pin map, external memory, regulator and fitted silicon revision;
- final MCU/board/BOM for the helmet and whether nRF52840 remains the final product baseline;
- BLE module, radio stack, antenna, pairing and RF qualification;
- exact IrDA transceiver/controller/pin route and physical optical acceptance;
- battery chemistry/cell/charger/fuel gauge/rails/current limits/charge profile/runtime;
- LED/buzzer/haptic component and human-factors limits;
- mechanical geometry, sensor placement, optical contact, materials, enclosure and PPE conformity;
- calibration coefficients and validity periods;
- HR/SpO2/fall algorithms, numeric thresholds and scientific/clinical performance;
- remote deployment and tenant model.

Each unresolved decision must be closed by a source-backed ADR or exact profile evidence before it becomes a default or a support claim.

## 8. Acceptance and evidence boundary

This ADR is accepted as a software architecture and reference-target decision. It does **not** mean that Issue #613 has implemented the STM32 BSP or that any physical STM32 board is supported.

- CANDIDATE, DESCRIPTOR_VALID, CAPABILITY_COMPATIBLE, DRIVER_IMPLEMENTED, HOST_CONFORMANT, TARGET_BUILD_VERIFIED, SIMULATOR_VERIFIED and PHYSICALLY_VERIFIED remain distinct support states as defined in ADR 0028.
- No new physical evidence is created by this ADR.
- No procurement, charging, human-data collection, clinical validation, PPE/safety certification or production deployment is authorized.
- M4-GATE #81 and M5 gates #82–#88 retain their existing dependencies and authority.
