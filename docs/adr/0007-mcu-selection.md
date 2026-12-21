# ADR 0007 — MCU baseline selection

- **Status:** ACCEPTED — nRF52840 MCU-family baseline; PCA10056 laboratory reference board only
- **Decision date:** 2026-12-12
- **Decision Issue:** https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/511
- **Research source:** https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/67
- **Evidence basis:** revision-pinned research and source refresh recorded below; no physical possession or hardware verification is claimed.

## 1. Decision statement

**Decision: select the Nordic nRF52840 SoC family as the initial firmware MCU baseline. Select the Nordic nRF52840 DK PCA10056 only as the laboratory development/reference board for firmware bring-up, debugging, and alignment with the available Renode model.** This is an engineering platform decision grounded in the documented Embassy chip support, Rust Cortex-M4F target, 1 MiB Flash / 256 KiB RAM capacity, and existing Renode DK/CPU model. It gives the project the lowest-friction path across its Rust-first firmware and simulation workflow without introducing a second core before a demonstrated need exists.

This does not select a final helmet PCB, production module, exact order code/package, fitted silicon revision, or physical assembly. The PCA10056 is a development board, not a helmet-ready product or PPE component. Its use as the reference platform does not establish that one is physically available to the project.

The nRF52833 remains a smaller single-core alternative if later measured resource requirements permit it. The nRF5340 remains a future alternative only if measured compute/memory needs or a justified application/network-core separation outweigh dual-core, power-domain, debug, and build complexity. Neither is selected as the initial baseline.

This decision MUST NOT be interpreted as:
- selection of an exact MCU order code, package, silicon revision, production module, or final helmet board;
- procurement, assembly, installation, or sampling authorization;
- approval of sensor interface assignment, pin mapping, ADC configuration, DMA schedule, task priorities, clock configuration, or watchdog period;
- approval of any current, duty-cycle, battery-life, radio-activity, sampling-rate, latency, memory, or WCET assumption;
- evidence of physical hardware operation, power consumption, physiological accuracy, or safety/regulatory compliance.

## 2. System constraints and milestone boundary

The canonical engineering specification requires Embassy firmware, timer/DMA-capable acquisition, monotonic timestamps, bounded queues, watchdog/power supervision, and local outputs, while keeping hardware-specific code behind typed HAL contracts. The research recommendation and engineering trade-offs are agent-owned decisions under ADR 0017; no separate owner yes/no or mechanical human gate is required for this T0 research deliverable. Exact physical BOM, package/revision, pin mapping, sensor placement, sampling, procurement, and physical test scope remain outside this ADR and require the applicable owner/purchasing/safety decisions before those external actions. Numeric power/performance targets remain unset.

M1-GATE and M2-ENTRY were accepted by canonical workflow Run #46882831102. M2-MCU research #67 and M2-PROTO #69 are closed; firmware implementation #70 was accepted after exact post-merge Tier 2 run #48824617469 and evidence publication PR #476. This ADR records the explicit MCU-family baseline for future target-specific work. Physical integration remains inadmissible until exact hardware identity, safe procedure, and applicable purchasing/site prerequisites are satisfied.

## 3. Selected MCU family — Nordic nRF52840 (exact physical variant unresolved)

### 3.1 Silicon and datasheet evidence

- Vendor: Nordic Semiconductor.
- Device evaluated: nRF52840 SoC family; no package or ordering code selected.
- **Product Specification:** nRF52840 Product Specification, document 4413_417, **revision 1.11**, dated October 2024. Nordic's revision history identifies v1.11 as the October 2024 revision. Use the versioned PDF for revision-specific design work; Nordic's HTML rendition follows the latest version.
- **Silicon errata:** nRF52840 Revision 3 Errata, **v1.4**, dated 2026-05-11. The applicable errata depends on eventual silicon revision. The physical silicon revision is unknown; Revision 3 errata is a relevant production-revision reference, not proof that any future device is Revision 3.
- Sources:
  - https://docs.nordicsemi.com/r/bundle/ps_nrf52840/
  - https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/rev_history.html
  - https://docs.nordicsemi.com/r/bundle/comp_matrix_nrf52840/page/comp/nrf52840/nrf52840_doc_ref_design_files_overview.html
  - https://docs.nordicsemi.com/r/bundle/errata_nrf52840_rev3/page/err/nrf52840/rev3/latest/err_840_changelog.html


### 3.1.1 Source refresh — 2026-11-30

A fresh read of Nordic's official nRF52840 documentation matrix and revision history on 2026-11-30 found:

- The Product Specification remains **v1.11 (October 2024)**; the current revision-history page does not identify a newer Product Specification revision. Do not confuse updates to the documentation/compatibility matrix with a new silicon Product Specification.
- Nordic's nRF52840 documentation/compatibility matrix revision history was updated **2026-11-11**. Its 2026-10-09 entry records updated SoC revisions/variants and the availability of Revision 1 Errata v2.0, Revision 2 Errata v1.8, and Revision 3 Errata v1.4. The eventual part's actual silicon revision remains unknown, so the corresponding errata must be selected only after the exact part/marking is known.
- Revision 3 Errata v1.4's anomaly list also includes **No. 279**: the Bluetooth Coded PHY CI field RFU value is not handled automatically. The radio configuration and compatibility review must account for this if that PHY mode is ever selected; no radio mode is selected by this ADR.
- The current docs.rs build of **embassy-nrf 0.11.0** continues to list the nrf52840 chip-selection feature and an SAADC driver module. This is HAL API evidence, not proof of Renode SAADC emulation, repository firmware compilation, analog correctness, or physical support.
- Renode's supported-board documentation, last updated **2026-11-27**, still lists the Nordic nRF52840 Development Kit. The enumerated model peripherals remain the basis for the model-gap analysis below; board presence does not imply full silicon peripheral emulation.

Sources (official primary sources; accessed 2026-11-30):
- Nordic nRF52840 Product Specification revision history: https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/rev_history.html
- Nordic nRF52840 documentation/compatibility matrix revision history: https://docs.nordicsemi.com/r/bundle/comp_matrix_nrf52840/page/comp/nrf52840/revision_history.html
- Nordic nRF52840 Revision 3 Errata, new and inherited anomalies: https://docs.nordicsemi.com/r/bundle/errata_nrf52840_rev3/page/err/nrf52840/rev3/latest/err_840_new.html
- Embassy nRF HAL 0.11.0 documentation: https://docs.rs/embassy-nrf/0.11.0/embassy_nrf/
- Rust target support: https://doc.rust-lang.org/rustc/platform-support/thumbv7em-none-eabihf.html
- Renode supported boards: https://renode.readthedocs.io/en/latest/introduction/supported-boards.html

### 3.2 Datasheet-level capabilities

The specification identifies a 64 MHz Arm Cortex-M4F, 1 MiB flash, 256 KiB RAM, 48 GPIOs, and these relevant peripherals:
- SAADC: 12-bit, up to 200 ksps, eight configurable input channels;
- five 32-bit TIMER instances, three RTC instances, PPI, GPIOTE and GPIO;
- SPIM/SPIS, TWIM/TWIS, UARTE/UART with EasyDMA;
- PWM, QSPI, USB full-speed device, PDM and I2S;
- watchdog, temperature sensor, comparators/LPCOMP, RNG and radio;
- CryptoCell 310 and AES/CCM-related hardware support.

These are silicon-level capabilities only. Exact peripheral instance counts, pin multiplexing, EasyDMA constraints, simultaneous resource conflicts, electrical limits, analog accuracy, package pin availability and board-level routing must be checked against the exact package/revision and later hardware design. No sensor-to-peripheral mapping is implied.

### 3.3 Embassy compatibility

- Published crate documentation examined: **embassy-nrf 0.11.0**.
- Its chip-selection feature list explicitly includes **nrf52840**. The HAL provides blocking and async APIs for nRF peripherals, optional RTC1 time-driver integration, and notes that peripheral support differs by chip.
- Sources:
  - https://docs.rs/embassy-nrf/0.11.0/embassy_nrf/
  - https://docs.rs/crate/embassy-nrf/0.11.0/
  - https://docs.embassy.dev/embassy-nrf/0.11.0/nrf52840/
- This establishes chip-family/HAL support, not successful compilation of this repository's future firmware or correctness of any particular async/DMA arrangement. Each peripheral used by firmware must be checked in the exact chip-specific API and validated by tests.
- EasyDMA buffers must reside in RAM. Embassy's documentation warns that immutable data may be placed in flash and therefore be unsuitable for EasyDMA.

### 3.4 Rust target and toolchain

- Cortex-M4F maps to Rust target **thumbv7em-none-eabihf** (Armv7E-M hard-float). Rust's platform documentation lists Cortex-M4F support for this target and identifies it as Tier 2 with bare-metal core/alloc support:
  - https://doc.rust-lang.org/rustc/platform-support/thumbv7em-none-eabihf.html
  - https://doc.rust-lang.org/rustc/platform-support.html
- Repository toolchain currently pins **Rust 1.83.0** in rust-toolchain.toml; workspace rust-version is 1.83.
- The current firmware scaffold is pinned to **embassy-nrf 0.8.0** with the repository's Rust 1.83.0 toolchain. Issue #70 records a successful exact post-merge Tier 2 run #48824617469, including the nRF52840 release cross-build and Renode boot assertions; evidence publication PR #476 is merged. This proves the bounded simulator startup contract for that pinned scaffold, not full peripheral, sensor, analog, power, or physical support. The separately researched Embassy 0.11.0 API is not the selected dependency and must not be substituted without a reviewed lockfile/toolchain update and exact-target CI proof.
- A soft-float target (thumbv7em-none-eabi) is technically available, but this ADR does not choose ABI or target flags.

### 3.5 Renode model availability and limits

- Renode documents the Nordic nRF52840 Development Kit as a supported board. Its current CPU platform description platforms/cpus/nrf52840.repl models Cortex-M4, flash/RAM, UART, RTCs, watchdog, PPI, clock, I2C, SPI, GPIO/GPIOTE, timers, I2S, PDM, radio, RNG, ECB and EGU.
- Sources:
  - https://renode.readthedocs.io/en/latest/introduction/supported-boards.html
  - https://github.com/renode/renode/blob/master/platforms/cpus/nrf52840.repl
  - https://github.com/renode/renode/releases (Renode 1.17.1 was listed as latest on access date)
- This is useful for CPU/interrupt, timer/RTC, GPIO, UART, I2C/SPI, watchdog, and selected radio/audio/software-peripheral integration tests.
- **Model gaps:** the inspected platform description does not instantiate nRF52840 SAADC, PWM, QSPI, USB device controller, NFC, TEMP, COMP/LPCOMP, or full power-management/current-consumption behavior. The model's existence does not establish that every silicon peripheral is emulated. ADC acquisition and analog sensor behavior cannot be treated as simulated merely because the chip has SAADC in silicon.
- Renode's model is not an electrical, analog, RF-environment, battery, regulator, sensor, or current-consumption model. It cannot verify sensor accuracy, analog front-end noise, real DMA timing under all conditions, radio coexistence/antenna behavior, actual power draw, battery life, thermal behavior, or physical board routing. Unmodeled peripherals require mocks/stubs or separate test backends, and those tests must be labelled accordingly.
- A Renode model issue concerning active-low nRF52840 DK button GPIO configuration was resolved by configuring the input as inverted. This illustrates that board wiring/polarity belongs to the board-specific model and must not be inferred from the SoC:
  - https://github.com/renode/renode/issues/261

### 3.6 Power evidence and caveats

Nordic's Product Specification provides component-level reference points including approximately 0.4 µA at 3 V in System OFF with no RAM retention, approximately 1.5 µA at 3 V in System ON with no RAM retention and RTC wake, and radio figures around 4.8 mA TX at 0 dBm and 4.6 mA RX under stated datasheet test conditions. These are **datasheet operating points**, not a device-level power estimate, application average, battery-life prediction, or approved budget. They depend on configuration and exclude or depend on regulator, clocks, peripheral activity, external components, sensor power, board leakage, radio duty cycle, antenna, and firmware behavior.

The latest Revision 3 errata adds issues directly relevant to low-power evaluation:
- No. 275: static 300 µA current after COMP has been enabled;
- No. 276: static 400 µA current after SAADC is disabled in scan mode;
- No. 277: static current 300 µA higher than expected with PIN_CNF:SENSE enabled.
- No. 279: Bluetooth Coded PHY CI field RFU value is not handled automatically (relevant only if that radio mode is selected).
Source: https://docs.nordicsemi.com/r/bundle/errata_nrf52840_rev3/page/err/nrf52840/rev3/latest/err_840_changelog.html

**Embassy driver/workaround cross-check (2026-11-30):** The Embassy nRF HAL changelog records that release **0.8.0 (2025-09-30)** added an SAADC reset-on-drop change specifically for nRF52 anomaly 241 (static current after SAADC is disabled). The inspected 0.11.0 line therefore post-dates that driver change. This is useful evidence that the HAL has addressed one known SAADC lifecycle/power issue, but it does **not** establish that the driver handles Revision 3 anomaly 276 (static 400 µA after SAADC is disabled in scan mode), nor does it remove the need to inspect the exact 0.11.0 source and applicable silicon errata before using scan mode. No power behavior is inferred for this repository or a future board.

Source (official published crate changelog, accessed 2026-11-30): https://docs.rs/crate/embassy-nrf/0.11.0/source/CHANGELOG.md

These errata demonstrate why headline sleep-current figures cannot be translated into a product power claim without exact silicon revision, register sequence, enabled peripherals, and measurement. Applicable errata details and workarounds must be reviewed against eventual silicon revision and firmware configuration. No sampling frequency, sensor duty cycle, radio interval, regulator choice, battery capacity, current budget, or battery-life assumption is approved here.

## 4. Alternatives

### 4.1 Nordic nRF52833

- Single-core 64 MHz Cortex-M4F, 512 KiB flash, 128 KiB RAM; relevant peripheral family includes SAADC, TIMER/RTC, PPI, GPIO/GPIOTE, SPI/TWI/UART with EasyDMA, PWM, USB, PDM/I2S and radio features.
- Embassy has an explicit nrf52833 chip-selection feature.
- Rust target family is the same thumbv7em-none-eabihf Cortex-M4F target.
- Nordic documentation identifies Product Specification v1.7 (June 2024) and Revision 2 Errata v1.4 (2026-05-11) in its current revision history/compatibility matrix. The eventual silicon revision must be established before choosing corresponding errata.
- Sources:
  - https://docs.nordicsemi.com/r/bundle/ps_nrf52833/
  - https://docs.nordicsemi.com/r/bundle/ps_nrf52833/page/rev_history.html
  - https://docs.nordicsemi.com/r/bundle/comp_matrix_nrf52833/page/comp/nrf52833/nrf52833_doc_ref_design_files_overview.html
  - https://docs.rs/embassy-nrf/0.11.0/embassy_nrf/
- Trade-off: smaller memory and fewer GPIO resources than nRF52840; no nRF52833 Renode CPU/board model was identified in the supported-board list or inspected nRF52840 platform source. Treat Renode support as **UNVERIFIED / no matching model identified**, not impossible to add.
- Assessment: credible lower-resource alternative, but less convenient for the current Renode-first verification plan.

### 4.2 Nordic nRF5340

- Dual-core SoC: application Cortex-M33 up to 128 MHz with FPU/DSP and 1 MiB flash/512 KiB RAM; network Cortex-M33 at 64 MHz with 256 KiB flash/64 KiB RAM. Nordic documents Bluetooth LE and 802.15.4-related capabilities, USB, QSPI, SPI, I2C, UART, timers, RTC, SAADC, PWM and watchdog functionality across the device/core architecture.
- Embassy exposes explicit nRF5340 application Secure/Non-Secure and network-core features (nrf5340-app-s, nrf5340-app-ns, nrf5340-net).
- Application core requires a Cortex-M33/Armv8-M target rather than the nRF52840 Cortex-M4F target; exact secure/non-secure target and memory/linker layout must be selected and built.
- Sources:
  - https://docs.nordicsemi.com/r/bundle/ps_nrf5340/
  - https://docs.nordicsemi.com/r/bundle/comp_matrix_nrf5340/page/comp/nrf5340/nrf5340_doc_ref_design_files_overview.html
  - https://www.nordicsemi.com/Products/nRF5340
  - https://docs.rs/embassy-nrf/0.11.0/embassy_nrf/
- Trade-off: more compute and memory, but dual-core ownership, inter-core communication, power domains, network/application firmware partitioning, security mode, and a more complex debug/build setup. No nRF5340 Renode platform/model was identified in inspected official Renode references; treat as **UNVERIFIED / no matching model identified**.
- Assessment: viable where application/network separation or memory headroom is a demonstrated requirement; that requirement has not yet been established.

### 4.3 Alternative screen — STM32WB55

ST's STM32WB family is a potential multiprotocol wireless alternative, and Embassy maintains an STM32 HAL with chip-specific generated capabilities. However, the evidence collected here does not establish the exact STM32WB55 part's Embassy feature/API coverage, exact datasheet/errata revision, or a supported Renode model. No model was identified in the inspected Renode supported-board list. It is therefore **not ranked as a verified alternative** and requires a separate exact-part research pass before being shortlisted.

Sources:
- https://www.st.com/en/microcontrollers-microprocessors/stm32wb-series/documentation.html
- https://docs.rs/embassy-stm32/latest/embassy_stm32/
- https://renode.readthedocs.io/en/latest/introduction/supported-boards.html

## 5. Comparative assessment (qualitative only)

| Criterion | nRF52840 | nRF52833 | nRF5340 | STM32WB55 |
|---|---|---|---|---|
| CPU | Cortex-M4F, 64 MHz | Cortex-M4F, 64 MHz | Dual Cortex-M33 | Part/configuration-specific |
| Memory | 1 MiB / 256 KiB | 512 KiB / 128 KiB | App 1 MiB / 512 KiB; net 256 KiB / 64 KiB | Exact part required |
| Embassy evidence | Explicit nrf52840 feature | Explicit nrf52833 feature | Explicit app-S/app-NS/net features | Family HAL exists; exact part unverified |
| Rust target | thumbv7em-none-eabihf | thumbv7em-none-eabihf | Armv8-M target; exact mode TBD | Exact core/part target TBD |
| Renode | nRF52840 CPU and DK model documented | No matching model identified | No matching model identified | No matching model identified |
| Model peripheral coverage | Partial; ADC/PWM/QSPI/USB etc. absent from inspected model | UNVERIFIED | UNVERIFIED | UNVERIFIED |
| Main benefit | Strongest current Renode/Embassy fit | Smaller single-core option | More compute/memory and dual-core radio partition | Different vendor/ecosystem option |
| Main risk | Renode gaps; errata power traps; 1-core capacity | Less memory and no identified Renode model | Dual-core complexity; no identified Renode model | Exact support and model evidence incomplete |

Qualitative fit is not a weighted score and does not approve any criterion as a requirement. No candidate has been measured on a physical board.

## 6. Evidence gaps and required follow-up

1. **Exact silicon/package:** establish exact order code, package and silicon revision only after a physical assembly is available for inspection; then use matching product specification and errata. PCA10056 is selected only as a laboratory reference board; no final helmet board is selected.
2. **Embassy build proof:** the current embassy-nrf 0.8.0 / Rust 1.83.0 scaffold has a passing exact-source nRF52840 release cross-build and Renode startup run (#70, Tier 2 #48824617469). Each newly used peripheral API, DMA arrangement, timing path, and sensor adapter still requires its own locked build and executable tests; an Embassy upgrade requires a separate reviewed lockfile/toolchain change.
3. **Peripheral/resource map:** after the exact candidate package and board-level constraints are established, map required sensor buses, ADC channels, DMA, timers, PPI/interrupts, GPIO, outputs and radio resources against package pins and simultaneous-use constraints. No pinout or sensor sampling choice is made here.
4. **Renode verification:** pin a Renode release and platform description; enumerate supported registers/interrupts for every peripheral used; add tests only for modeled behavior. Explicitly classify absent ADC/analog/power functions as mock-only or HIL-required.
5. **Power characterization:** only after explicit hardware/protocol authorization, create a separately approved measurement plan using exact silicon revision, regulator, board, sensors, radio configuration and firmware build. Record instrument, calibration, supply, temperature, firmware SHA, peripheral states, measurement windows and uncertainty. This ADR approves no experiment or numerical power threshold.
6. **Board-level review:** later assess antenna, regulator, battery charger/protection, sensor power rails, connectors, debug access, mechanical/thermal integration and layout. SoC capability does not prove board availability or suitability.
7. **Errata/workarounds:** review the complete applicable errata, not just revision-history headlines, and tie each workaround to a test and exact silicon revision.

## 7. Risks and residual uncertainties

- Datasheet feature presence is not proof of package pin availability or simultaneous peripheral use.
- Embassy support is not proof of application scheduling, DMA safety, timing, or low-power behavior.
- Renode peripheral models are incomplete and cannot be used as evidence for ADC analog behavior, electrical performance, RF quality, power consumption, or battery life.
- Rust target availability does not establish Embassy 0.11.0 compatibility with repository Rust 1.83.0.
- Datasheet current values are condition-specific; nRF52840 Revision 3 errata contains additional static-current failure modes.
- Actual silicon revision and package are unknown; errata applicability remains conditional.
- No physical board has been inspected, purchased, or tested.
- M1-GATE and M2-ENTRY were accepted by canonical workflow Run #46882831102. M2-MCU #67 and M2-PROTO #69 are closed; M2 firmware #70 has a passing exact post-merge Tier 2 run #48824617469 and evidence publication PR #476.
- No approved sampling, power, latency, memory, battery-life, or performance assumptions exist.

## 8. Accepted engineering decision

The initial firmware MCU baseline is **Nordic nRF52840**. The laboratory reference/development board is **Nordic nRF52840 DK PCA10056**. This selection is for firmware development, debugging, and the currently supported Renode model only. It is not a production or helmet-board selection and is not evidence that the hardware is physically available.

The decision prioritizes one well-supported single-core target across Embassy, Rust Cortex-M4F, and Renode. The available model is partial: SAADC/analog, full power behavior, sensor physics, RF environment, and physical electrical behavior remain outside its evidence boundary. These gaps must be covered by mocks or explicit physical HIL, never relabelled as simulation success.

Reopen the MCU choice only if a measured resource limit, required peripheral gap, supply/lifecycle issue, or a validated system requirement makes nRF52840 unsuitable. nRF5340 is not justified merely by having more capacity; nRF52833 is a fallback if a measured memory/resource budget supports it.

## 9. Scope and external-action boundary

- Selected MCU family: **Nordic nRF52840 — accepted firmware baseline**
- Selected laboratory reference board: **Nordic nRF52840 DK PCA10056 — development/debug reference only**
- Exact MCU order code/package/silicon revision and physical possession: **UNVERIFIED until physically inspected**
- Final helmet PCB/module/production board: **NOT SELECTED**
- Procurement/assembly/installation: **NOT AUTHORIZED**
- Sensor pin mapping and sampling: **NOT APPROVED**
- Power/current/duty-cycle/battery assumptions: **NOT APPROVED**
- Firmware target implementation: **nRF52840 is the selected target family; the Embassy 0.8.0 / Rust 1.83.0 simulator scaffold has exact-source Tier 2 build/boot evidence (#48824617469); peripheral-specific and physical support remain unverified**
- Research decision basis: official revision-pinned sources, Embassy feature evidence, Rust target support, Renode model coverage, errata, and explicit uncertainty.

This ADR does not authorize procurement, assembly, installation, sensor placement, sampling, power-budget assumptions, or physical testing. Those actions require their own exact scope, qualified safety controls, and applicable purchasing/owner authorization. This ADR resolves the M2-MCU family decision. Protocol-specific firmware work remains governed by the M2-PROTO decision and its dependencies. The base target cross-build and Renode startup are evidenced by #70 / run #48824617469; newly added peripheral integration still requires its own executable CI proof.

## 10. Source register

All sources below were accessed on **2026-11-30**. The source refresh in §3.1.1 records the 2026-11-11 Nordic documentation-matrix update and Errata anomaly 279. Version/revision values are stated only where the source exposes them. Dynamic documentation pages may change; versioned PDFs/crate docs and repository commits should be pinned before implementation.

| Source | Revision/version used | Evidence purpose |
|---|---|---|
| Nordic nRF52840 Product Specification | 4413_417 v1.11 (Oct 2024) | Silicon features, peripherals, electrical/current tables |
| Nordic nRF52840 Revision 3 Errata | v1.4 (2026-05-11) | Current-related errata and production silicon caveats |
| Nordic nRF52840 documentation matrix | Live matrix accessed 2026-11-30; revision history updated 2026-11-11 | Maps SoC revisions to product spec and errata; not itself a Product Specification revision |
| Embassy embassy-nrf | 0.11.0 | nRF52840/nRF52833/nRF5340 chip features and HAL support |
| Renode | 1.17.1 release page; nrf52840.repl on repository master at access time | Supported DK and peripheral model inventory |
| Renode supported boards documentation | latest accessed 2026-11-30; page last updated 2026-11-27 | Supported nRF52840 DK entry and model list |
| Rust Reference / rustc platform support | thumbv7em-none-eabihf target documentation accessed 2026-11-28 | Cortex-M4F target availability |
| Nordic nRF52833 Product Specification | v1.7 per Nordic revision history (June 2024) | Alternative memory/peripheral baseline |
| Nordic nRF52833 Revision 2 Errata | v1.4 (2026-05-11) | Alternative silicon-revision errata |
| Nordic nRF5340 Product Specification | Latest Nordic HTML rendition accessed 2026-11-28; exact PDF revision not frozen in this research pass | Dual-core and memory/peripheral alternative |
| ST STM32WB series documentation | Live documentation page accessed 2026-11-28 | Alternative screen only; exact part/revision not evaluated |
| Embassy embassy-stm32 | 0.6.0 | Family HAL existence only; exact STM32WB55 chip support not verified |
| Repository rust-toolchain.toml and Cargo.toml | main at d030bd40db94c45d9128edeab1cd768eabb05187 | Existing Rust 1.83.0 / rust-version 1.83 baseline |

## 11. Repository evidence snapshot

- Repository default branch observed at 29669b623e99f3b549c628584a4b52b086d18ff0 (2026-12-02), after the M1 evidence PR and canonical M1/M2 entry-gate workflow succeeded (Run #46882831102).
- rust-toolchain.toml: Rust 1.83.0, minimal profile, rustfmt and clippy.
- Workspace: Rust edition 2021, rust-version = 1.83. The firmware scaffold currently pins `embassy-nrf = 0.8.0`; its exact-source Renode/Tier 2 acceptance is recorded under #70 / run #48824617469. Embassy 0.11.0 in this ADR is comparative API research only and is not the selected firmware dependency.
- M1-GATE, M2-ENTRY, M2-MCU #67, M2-PROTO #69, and M2 firmware #70 are accepted in live GitHub state.
- Issue #67 is a T0 research task. ADR 0017 removes mechanical owner yes/no and human-gate labels for engineering research; the M2-ENTRY dependency is satisfied and no physical selection, procurement, or hardware validation is implied.


### Source refresh — 2026-12-02

A same-day check of the primary source pages reconfirmed the key candidate facts:

- Nordic's official nRF52840 Product Specification revision history still lists v1.11 (October 2024) as the latest Product Specification revision; the documentation/compatibility matrix has separate updates through 2026-11-11 and must not be mistaken for a new silicon specification.
- Nordic's official nRF52840 Revision 3 Errata remains v1.4 (2026-05-11), including the current-related anomalies No. 275–277 and Bluetooth Coded PHY No. 279. The actual future silicon revision remains unknown, so applicable errata cannot be finalized.
- The published Embassy nRF HAL 0.11.0 package still exposes the nRF52840 chip-selection feature; this is API support evidence, not proof that this repository builds or that every peripheral is emulated.
- Renode's current supported-board documentation still lists the Nordic nRF52840 Development Kit and its nRF52840 model. The documented board model remains partial and does not provide analog, SAADC, battery, RF-environment, or power-consumption validation.

Primary sources, accessed 2026-12-02:
- https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/rev_history.html
- https://docs.nordicsemi.com/r/bundle/comp_matrix_nrf52840/page/comp/nrf52840/revision_history.html
- https://docs.nordicsemi.com/r/bundle/errata_nrf52840_rev3/page/err/nrf52840/rev3/latest/err_840_changelog.html
- https://docs.rs/embassy-nrf/0.11.0/embassy_nrf/
- https://renode.readthedocs.io/en/latest/introduction/supported-boards.html

The 2026-12-12 decision selects the nRF52840 SoC family as the initial firmware baseline and PCA10056 as the laboratory reference board only. This refresh does not change the unresolved exact order code, silicon revision, physical possession, production-board, or procurement status.


## Subsequent firmware toolchain update — 2026-12-21

The Rust 1.83.0 statements and Tier 2 evidence above describe the historical scaffold and remain historical evidence. PR #1107 moved the shared firmware toolchain to Rust 1.88.0 after the locked firmware dependency graph required that MSRV (`heapless 0.9.4`). Current nRF52840 and second-vendor builds use Rust 1.88.0; this does not change the ADR's physical-board or HIL acceptance boundary.
