# ADR 0022: Power budget, brownout behavior, and safe energy lifecycle

- Status: ACCEPTED — CONDITIONAL ARCHITECTURE; COMPONENT AND NUMERIC SELECTION DEFERRED
- Date: 2026-11-30
- Decision authority: repository-owner-authorized engineering agent under Issue #189
- Related: Issue #189, Issue #79 / M4-HARDWARE, Issue #67, ADR 0006, ADR 0017, HAZ-07, NFR-05
- Scope: subsystem power-state inventory, energy model, brownout and persistence behavior, load shedding, helmet integration, and future measurement/HIL plan

## 1. Context and evidence boundary

A nominal sum of component typical currents is not a battery-life estimate. The eventual device includes state-dependent sensor and LED activity, MCU and radio bursts, startup overlap, regulator losses, storage operations, indicators/haptics, and possible accessories. Battery impedance, protection circuitry, temperature, aging, cable resistance, and transient response can cause voltage collapse even when average energy appears sufficient.

The project has not selected an exact production board, silicon revision, battery chemistry/cell/pack, regulator, charger, enclosure, accessory configuration, or sampling/duty-cycle profile. No board-level current or voltage measurements exist in this ADR. Therefore all product runtime, peak-current, brownout, thermal, mass, and full-shift claims remain UNVERIFIED. Datasheet values below are component-specific examples, not system measurements or final design parameters.

This ADR records a conditional architecture and a testable future method. It does not authorize procurement, battery assembly, charging experiments, physical testing, deployment, certification claims, or medical/worker-safety claims.

## 2. Source-backed observations

### 2.1 Candidate MCU: Nordic nRF52840 (conditional only)

The Nordic nRF52840 Product Specification, Power supply chapter (online specification accessed 2026-11-30), documents:
- An optional power-fail comparator (POF) that raises POFWARN when the configured supply threshold is crossed.
- When POF warning is enabled and supply is below threshold, the NVMC prevents flash write operations.
- A fixed brownout reset detector that holds the MCU in reset when voltage is too low for safe operation.
- POF is not active in System OFF, or in System ON while HFCLK is not running.
- LDO and DC/DC configurations; DC/DC efficiency depends on supply/output difference and requires the specified external LC filter.

This is useful but not sufficient as the only power-fail mechanism. The inactive POF states mean firmware cannot assume an early warning is continuously available through every low-power state. The POF event cannot be treated as permission to finish a flash write: the NVMC write inhibit is a hard boundary. The design must tolerate interrupted persistence without relying on a last-second write.

Two additional Revision 1 errata are directly relevant. Anomaly 197 applies to specified Revision 1 build codes (CKAA-Cx0, QIAA-Cx0) when REG0 DCDC is used in high-voltage mode: VDD can fall below specification on low-power transitions and potentially reset the device. Its workarounds trade regulator efficiency/external-circuit supply capability against higher idle current. Anomaly 242 states that an NVMC write or erase while POFWARN is asserted can hang the CPU (and with low probability can hang if POFWARN asserts during an ongoing operation); the documented workaround says not to attempt NVMC write/erase while EVENTS_POFWARN is asserted. Firmware must therefore gate flash operations against the power-fail state and the exact silicon errata; it must not try a final save after POFWARN. These anomalies apply to the stated Revision 1 build codes, not automatically to every nRF52840 revision. Exact silicon revision and applicable errata must be pinned for any selected board.

Sources:
- Nordic nRF52840 Product Specification, POWER — Power supply: https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/power.html
- Nordic nRF52840 Revision 1 Errata, anomaly 197: https://docs.nordicsemi.com/r/bundle/errata_nrf52840_rev1/page/err/nrf52840/rev1/latest/anomaly_840_197.html
- Nordic nRF52840 Revision 1 Errata, anomaly 242: https://docs.nordicsemi.com/r/bundle/errata_nrf52840_rev1/page/err/nrf52840/rev1/latest/anomaly_840_242.html

### 2.2 Candidate optical AFE: Analog Devices MAX86141

Analog Devices' MAX86141 product page identifies Data Sheet Rev. 5 (2023-08-24) and specifies a 1.8 V main supply plus a separate 3.1–5.5 V LED-driver supply. The product summary reports optical readout-channel current below 10 µA typical at 25 samples/s and shutdown current 0.6 µA typical. These figures do not represent total system current with LED pulses: the device has programmable high-current LED drivers, and LED current, pulse width, sample rate, integration time, multiplexing and optical configuration materially affect the energy budget. Inserting the readout-channel figure as the complete PPG subsystem load would be invalid.

Source:
- Analog Devices MAX86141 product page and linked Data Sheet Rev. 5: https://www.analog.com/en/products/max86141.html

### 2.3 Candidate IMU: TDK InvenSense ICM-42686-P

TDK InvenSense datasheet DS-000348 Rev. 1.4 (2024-11-19) reports 0.70 mA for six-axis low-noise mode and documents low-power modes and wake-on-motion functions. The quoted low-noise figure is a mode-specific typical value, not the current for every ODR, filter, FIFO, interface, or duty cycle. The exact operating mode and configuration must be measured and retained in the test record.

Source:
- TDK InvenSense ICM-42686-P datasheet DS-000348 Rev. 1.4: https://invensense.tdk.com/wp-content/uploads/documentation/ds-000348__icm-42686-p-datasheet.pdf

### 2.4 Power-path architecture example: TI bq25120A (not selected)

Texas Instruments bq25120A datasheet SLUSD08A, Rev. A (May 2017, revised January 2018), illustrates an integrated wearable-oriented charger, power path, buck regulator, load switch/LDO, battery monitor and ship mode. Its datasheet specifies a 700 nA typical buck quiescent current with no load and up to 300 mA charge current. These are device-specific published values, not evidence that this IC is compatible with the project's eventual cell, peak loads, thermal envelope, sourcing needs, or board. The datasheet separately specifies a configurable buck regulator rated up to 300 mA; the charger current limit and buck-output rating describe different functions and must not be conflated. Neither rating establishes the transient capability of an eventual complete system or the battery-side current under a particular load.

A relevant conditional cross-check exists with the candidate Vishay TFBS4711 in ADR 0011: its datasheet specifies IRED current limiting of 200 mA minimum, 300 mA typical and 430 mA maximum under the stated test conditions, and recommends local supply decoupling/buffering in its application circuit. This is a pulsed emitter-side load specification, not a directly interchangeable battery-input current and not a reason to add 430 mA to a charger-current rating. The actual input waveform depends on the selected rail topology, pulse duty/width, conversion path, other simultaneous loads and losses. If this transceiver or another pulsed optical load is used, the profile review must trace the current path from the emitter rail to the source, check regulator transient response and current limits, battery/path impedance, PCB/connector resistance, capacitor ESR/ESL and rail droop, and verify the result with synchronized measurements on the exact assembly. No candidate is selected by this note.

It is evidence that a compact integrated power-path architecture is a viable alternative to a discrete charger/regulator design, not a component selection or endorsement.

Source:
- Texas Instruments bq25120A datasheet SLUSD08A Rev. A: https://www.ti.com/lit/ds/symlink/bq25120a.pdf

### 2.5 Helmet integration evidence

A 2025 smart-helmet feasibility study reports that battery and cabling contributed to a substantial prototype assembly mass; the authors moved the battery to a pocket for a later configuration. This supports evaluating mass distribution, cable routing, snag/entanglement, connector retention, and suspension/ventilation interference. Its particular mass and regulatory interpretation must not be generalized into a limit for this product or substituted for the actual helmet manufacturer's instructions and applicable PPE conformity assessment.

A separate 2025 VSLAM helmet review reports short operating time for camera/processor-heavy systems. That workload is not comparable to this project's proposed sensor-oriented architecture; its runtime numbers are deliberately excluded from our energy model.

Sources:
- Raghunath & Ghaffar, “Developing an IoT-Enabled Smart Helmet for Worker Safety,” Safety 2025, 11(3), 89: https://www.mdpi.com/2313-576x/11/3/89
- Merchán-Cruz et al., “Smart Safety Helmets with Integrated Vision Systems…,” Sensors 2025, 25(15), 4834: https://www.mdpi.com/1424-8220/25/15/4834

## 3. Decision

Adopt these conditional system-level design rules:

1. Treat the battery, protection, charging/power-path, regulator rails, always-on supervision, and individually switched loads as explicit blocks. Do not connect an unprotected cell directly to a system rail or assume the MCU's internal BOR alone provides orderly shutdown.
2. Keep the final cell chemistry, pack topology, capacity, charger, regulator, supervisor, connector, rail voltages, thresholds and physical placement UNSELECTED until a profile-specific design records exact compatible components and revisions with the required electrical, power, mechanical and evidence review. Issue #79 is a reversible candidate research record only; it does not select these components and is not a prerequisite for hardware-neutral power architecture or software work.
3. Require a power-fail path whose coverage is documented for every intended operating state. An MCU-internal POF that is inactive in System OFF or System ON without HFCLK cannot, by itself, satisfy an always-available early-warning requirement. Evaluate an independent supervisor/comparator or a guaranteed wake/monitor strategy; verify quiescent current and reset behavior on the actual board.
4. Treat brownout as an expected interruption, not an exceptional condition. Firmware must never depend on writing a final record after POFWARN. Persistent data must use recoverable, integrity-checked records and boot-time validation.
5. On energy degradation, shed nonessential display/telemetry work before altering sensor sampling semantics or disabling core fault handling. If required sensing can no longer be maintained, explicitly enter a degraded/fault state and mark affected measurements invalid; do not silently lower ODR, LED drive, quality gates or alert capability.
6. A hard power loss may prevent any final local indication or record. Do not promise alert delivery or data durability after voltage falls below hardware limits. On restart/reconnect, expose reset/power-loss and recovery status rather than presenting an uninterrupted healthy session.
7. Keep charging state separate from USB data/power presence. Input attach, battery charging, system powering, battery removal and reverse-current behavior must be independently specified and tested for the selected power-path IC.
8. Keep helmet integration and battery placement as a separate mechanical/safety decision. Consider helmet-mounted and body/belt-mounted packs; neither is selected here. A tether introduces snag, strain-relief, connector-retention and emergency doff risks; added helmet mass and altered suspension/ventilation can affect PPE suitability. No certification or compliance claim is made.

This is an architecture decision, not a runtime or battery-life approval.

## 4. Alternatives and trade-offs

### A. Protected battery pack + separate charger/power-path + discrete regulators/supervisor

Advantages: independent choice of pack protection, charger, power rails, always-on supervisor and load switches; potentially clear separation of functions; and the option to keep a supervisor active during MCU deep sleep if its selected quiescent current and wiring support that requirement.

Disadvantages: more components, board area, routing, quiescent-current contributors and failure modes; additional opportunities for incorrect sequencing, reverse current, regulator dropout, and incompatible thresholds; and a larger compatibility/thermal verification burden.

### B. Protected rechargeable pack + integrated wearable PMIC/power-path

Advantages: charging, system power path, regulation, load switching and battery monitoring can be combined in fewer components; this may reduce board area and simplify charging/system-load arbitration. TI bq25120A is a documented example of this class.

Disadvantages: integrated features do not prove compatibility with the final cell or peak sensor/radio/haptic loads. PMIC-specific charge limits, input limits, thermistor policy, dropout, thermal behavior, and fault signaling may constrain the design. An integrated PMIC monitor may not provide independent brownout coverage during all MCU sleep states; this must be verified.

### C. Direct battery rail with minimal regulation/protection

Rejected as the project reference architecture. Cell voltage varies with state of charge, load, temperature and aging; a direct rail may violate subsystem input limits during discharge or transients and does not inherently solve charging, reverse-current, load-shedding or orderly persistence. A future exact component combination could justify a simpler rail, but it must still satisfy the same protection, supervision and measurement requirements.

### Decision between A and B

Do not choose A or B until #79 identifies the actual pack/cell and system load envelope. Carry both as viable topology candidates. The minimum invariant is a protected energy source, correctly rated regulated rails, explicit power-path/charging behavior, independently justified power-fail coverage, and recoverable persistence. Do not optimize for part count before peak-load, fault, and integration evidence exists.

## 5. Parameterized energy and peak-load model

For each subsystem and operating state, record rail voltage V, measured or datasheet current I, active fraction/duty cycle D, state duration T, regulator efficiency η including the exact load point, startup/inrush profile and peak current, tolerance, temperature, aging and measurement uncertainty, and source type (datasheet typical/min/max, vendor characterization, or measured board value).

For an interval T, estimate rail energy as:

E_rail = sum over states and subsystems of [V(i,s) × I(i,s) × D(i,s) × T(s)]

Convert each rail contribution to battery-side input energy using the measured/qualified conversion efficiency and include regulator quiescent, protection, supervisor, charger standby and leakage currents. Do not add currents from different voltage rails as though they were directly interchangeable. Integrate battery-side voltage and current over time for final measured energy:

E_battery = integral of V_battery(t) × I_battery(t) over time

Report Wh and the underlying current/voltage profiles. mAh alone is not comparable across different nominal voltages or pack topologies. Do not convert nominal capacity into a shift-runtime claim without usable-capacity, temperature, aging, discharge-rate, cutoff, protection and uncertainty evidence.

Peak-load analysis is separate from average-energy analysis:
- Sum concurrent load profiles at the actual rail and battery input, including radio TX/RX, PPG LED pulse edges, sensor startup, flash operations, haptics, indicators and CPU wakeups.
- For a candidate pulsed emitter, follow its actual supply pin and conversion path rather than comparing its peak current directly with a charger-current limit. The TFBS4711 IRED current figures in ADR 0011 are emitter-side, datasheet-condition values; they are not a measured battery-input current. Separately verify charger, regulator, power-path, battery and interconnect limits under the actual pulse waveform and concurrent system load.
- Include pack internal resistance, protection-FET resistance, connector/cable resistance, PCB copper, regulator dynamic response, output capacitance and capacitor ESR.
- Use measured voltage at the load pins, not only open-circuit cell voltage.
- A first-order ΔV ≈ I_peak × R_path estimate is only a screening approximation; it does not replace time-domain transient measurement or battery impedance characterization.
- Ensure all rails remain within selected components' operating limits under the worst credible overlap, with margin justified from source tolerances and measurements.

### Subsystem inventory

| Subsystem | States to model | Current/energy evidence now | Missing parameters |
|---|---|---|---|
| MCU/core | System OFF, System ON low-power, active CPU, peripheral/DMA activity, reset/startup | nRF52840 candidate spec has state-specific scenarios; no selected revision/board | exact silicon, clock, memory retention, firmware duty cycle, rail current |
| Radio | idle, advertising, connection, TX, RX, reconnect, burst/retry | nRF52840 candidate has distinct radio TX/RX specifications | payload/interval, TX power, retries, antenna, link mode, burst concurrency |
| PPG AFE/LED | shutdown, readout, LED pulse train, FIFO/SPI, startup | MAX86141 Rev. 5: readout channel <10 µA typical at 25 sps; shutdown 0.6 µA typical; separate 3.1–5.5 V LED rail | LED currents/pulse widths, wavelengths, sample rate, mux, integration, optical configuration, LED-rail efficiency |
| IMU | off, wake-on-motion, low-power, low-noise, FIFO, interrupt | ICM-42686-P DS-000348 Rev. 1.4: 0.70 mA typical 6-axis low-noise mode | selected ODR/filter/FIFO/clock/interface and measured transitions |
| Storage | idle, read, program, erase, recovery scan | no complete selected storage power profile | internal/external flash choice, page/erase energy, transaction duration, brownout behavior |
| Indicators/haptics | off, status, alert pattern, startup pulse | no selected hardware | peak current, duty, alert requirement, thermal limit |
| Link/accessories | IrDA/optical TX/RX, transceiver startup, optional accessories | candidate transceiver not selected | exact part, pulse current, duty, regulator rail, simultaneous operation |
| Power conversion | LDO/DC-DC, load switches, power path, charger, protection | nRF regulator guidance and TI PMIC example only | selected topology, efficiency curves, quiescent current, dropout, thermal and transient response |
| Battery/pack | rest, nominal discharge, peak discharge, cutoff, charge, storage, disconnected | no selected chemistry or pack | usable Wh, ESR, protection thresholds, temperature range, cycle aging, self-discharge, vendor limits |
| External interfaces | USB attach/detach, powered operation, charging, debug/programming | nRF52840 USB behavior is documented for candidate silicon | actual USB/power-path isolation, reverse-current protection, simultaneous charge/load policy |

Every missing parameter above remains UNVERIFIED. Do not fill gaps with typical values from unrelated products.

## 6. Energy-aware operating and fault policy

The firmware power policy must be explicit, observable, deterministic and versioned. It must not silently change measurement meaning.

1. NORMAL: all configured functions operate under the selected, measured power profile. Report source, battery/rail status and reset cause where available.
2. ENERGY_DEGRADED: a qualified low-energy warning has occurred. Stop optional display refresh and nonessential telemetry/retries first; reduce nonessential logging. Preserve local core processing, sensor fault reporting, watchdog and the configured local alert path for as long as their rails remain valid. Record the degradation state and reason.
3. MEASUREMENT_UNAVAILABLE: if a required sensor or its supply must be disabled, or configured acquisition cannot be sustained, explicitly invalidate that channel and enter its existing FAULT semantics. Do not report a stale or reduced-rate measurement as healthy. Do not alter ODR, LED current, filter, quality gates, or thresholds without a separately versioned and verified operating profile.
4. POWER_FAIL_WARNING: stop starting new nonessential work and do not initiate a flash write. Respect hardware write-inhibit behavior. Do not attempt a final flash write after the warning. Keep RAM-only handling bounded and allow reset/power removal.
5. BROWNOUT/RESET: hardware reset may occur without a final firmware action. Boot must capture available reset-cause information, validate persistent records, discard incomplete/corrupt tails, and mark the previous session interrupted.
6. UNPOWERED: no sensing, alerting, telemetry, or persistence is promised. On next power-up, expose a new session and power-loss boundary; never silently join pre- and post-reset samples into a continuous healthy session.

Load-shedding priority:
- First: optional display/animation and nonessential radio/telemetry traffic, repeated retries and noncritical background work.
- Preserve: core fault detection/reporting, configured local alert control, watchdog/health supervision, and required acquisition while within verified power limits.
- If required acquisition cannot be maintained: mark it invalid and report FAULT rather than hiding the loss.
- Never disable the only available fault monitor or silently trade sampling quality for runtime.

This policy does not promise that local alerting survives complete battery removal or voltage below hardware operating limits.

## 7. Brownout and persistence requirements

- Configure a warning threshold only after deriving it from the selected battery discharge curve, regulator dropout, MCU/sensor minimum operating voltages, supervisor tolerance/hysteresis, pack protection cutoff, and worst-case load sag. The threshold is not a generic percentage or copied MCU BOR voltage.
- Establish threshold ordering and margin: early warning must occur above the lowest rail's unsafe region and above pack-protection cutoff with enough time under worst-case load for non-persistent load shedding. This time margin must be measured, not assumed.
- POF/BOR/reset sources are distinct. Store and report reset reason when hardware exposes it; do not infer a low-battery cause from a generic reset.
- Persistent records must be append-only or copy-on-write, sequence-numbered, length-bounded, versioned, and protected by checksum/CRC. A record is accepted only when its full header, payload and commit/integrity fields validate.
- Never update the only valid copy in place. Use at least two independently recoverable slots or an append-only journal with explicit generation/sequence ordering, subject to selected flash endurance and atomicity rules.
- On boot, scan records deterministically, select the newest fully valid committed record, ignore incomplete tails, and emit a recovery/interruption event. The exact storage algorithm must be proven against the selected flash's page/program/erase rules.
- Do not claim CRC makes a torn write impossible; CRC only detects many corrupt/incomplete records. Validate recovery with power interruption at every program/erase boundary on actual hardware.
- Keep critical fault state in RAM while power is valid, but do not assume RAM survives BOR or unpowered intervals. A final flash flush is explicitly not required or attempted after POFWARN.

## 8. Charging, USB, and partial-power states

The selected design must specify and test USB absent/attach/valid/invalid/detach/rapid re-attach; system powered from battery or input; system off while charging; battery absent, protected pack disconnected, protection tripped, low-voltage recovery and pack replacement; charge enabled/complete/fault/temperature inhibit/input limit/thermal regulation; and reverse current/back-powering through system rails, USB, GPIO, SPI/I2C, debug or sensor interfaces.

USB presence is not proof that the battery is charging, and charging is not proof that the system is powered from the intended source. Prevent back-powering through unpowered sensors and debug interfaces using documented power sequencing, isolation/load switches or series protection as appropriate to the final design. Charging must use exact battery manufacturer's limits and a qualified charger/power-path design; no experimental cell charging is in scope.

## 9. Helmet mechanical and thermal integration

Evaluate helmet-mounted battery vs belt/pocket-mounted battery; mass, center of gravity, dynamic movement, impact exposure, attachment strength and doffing; cable/tether routing, snag/entanglement, strain relief, connector retention, ingress and abrasion; enclosure temperature, skin/head contact, ventilation, hot surfaces, regulator/LED/charger heat and battery temperature; and interference with suspension, shell drilling/adhesives, brim/visor, hearing/eye PPE and manufacturer-approved accessories.

No battery placement or attachment method is selected. Do not drill, bond, or modify a certified shell without explicit manufacturer-compatible design evidence and applicable assessment. The smart-helmet paper's prototype mass observations are a prompt to measure integration, not a transferable compliance limit. No PPE certification, helmet impact performance, thermal safety, or worker-safety claim is made.

## 10. Reproducible measurement plan (future, hardware-dependent)

### Instrumentation and setup
- Identify exact board revision, MCU silicon revision/build code, sensor part/revision, power IC, battery pack and firmware SHA.
- Use a calibrated power analyzer or source-measure unit for long-duration current/energy profiles, and an oscilloscope with appropriate differential probes/current shunt or current probe for fast transients.
- Use a programmable battery simulator/source for controlled voltage ramps and current limits before any cell is used. Physical battery tests require qualified equipment, vendor limits, safe fixtures and an approved test procedure.
- Measure voltage at battery terminals and each critical load rail simultaneously; record current, temperature, state transitions, reset cause and firmware event log against a common timebase.
- Record instrument model, calibration date, sample bandwidth/rate, shunt burden, wiring resistance, ambient conditions, setup metadata, and raw-data hashes outside GitHub if data are sensitive. Publish only sanitized derived evidence.
- Repeat across multiple units and runs where practical; report min/median/max, variation and uncertainty. A single nominal trace is not a reliability claim.

### Test matrix

| ID | Scenario | Measurements / expected evidence | Stop condition |
|---|---|---|---|
| PWR-01 | Deep sleep / System OFF | Battery current, wake sources, supervisor coverage, reset/restart semantics | Unintended wake, supervisor blind spot or rail outside limits |
| PWR-02 | MCU active / processing | Current by CPU/peripheral state, clock, RAM retention | Rail instability, thermal or component limit |
| PWR-03 | PPG startup and LED pulse train | LED-rail peak/average current, pulse waveform, AFE/rail sag | LED/AFE supply outside datasheet limits |
| PWR-04 | IMU mode transitions | Off/WOM/LP/LN current, startup time, FIFO and ODR | Missing/invalid samples or rail excursion |
| PWR-05 | Radio TX/RX/retry burst | Peak current, pulse width, voltage sag, reconnect burst | Reset, corrupted sample, or rail excursion |
| PWR-06 | Concurrent sensor + radio + haptic startup | Worst credible overlapping peak and recovery | Brownout or loss of required fault path |
| PWR-07 | Storage program/erase/recovery | Current waveform, transaction boundaries, record validity | Corrupt latest valid record or unrecoverable store |
| PWR-08 | Controlled voltage ramp and load step | POF/BOR threshold, hysteresis, warning lead time, reset cause | Threshold ordering violated or uncontrolled reset loop |
| PWR-09 | Power interruption at every storage boundary | Boot recovery, valid-record selection, interrupted-session marker | Accepted partial record or silent data continuity |
| PWR-10 | Repeated low-voltage restart | Reset count, boot loop behavior, recovery backoff, user-visible state | Unbounded reboot cycling or repeated writes |
| PWR-11 | USB attach/detach and battery absent/replace | Power-path transition, reverse current, reset reason, charge state | Backfeed, unsafe rail or unexpected charge behavior |
| PWR-12 | Temperature and aging envelope | Current, cell impedance, regulator efficiency, cutoff and thermal behavior | Manufacturer operating limit exceeded |
| PWR-13 | Helmet/belt mounting and cable routing | Mass distribution, retention, snag, ventilation and doffing assessment | Interference with PPE fit/use or mechanical damage |

### Acceptance evidence

Before closing the hardware-dependent portion, provide exact BOM and revisions with vendor datasheets/errata; measured state/rail current profiles and peak transients; measured energy for a fully defined operating profile with uncertainty and conservative margins; verified POF/BOR/reset and threshold ordering across relevant states; interrupted-write recovery results; charging, reverse-current, USB and pack-protection records; thermal and mechanical integration assessment; and traceability to HAZ-07 and NFR-05.

This ADR itself supplies none of those physical measurements. It defines what evidence must exist later.

## 11. Unresolved questions and explicit UNVERIFIED items

- Final MCU board, exact silicon revision/build code, REG0/REG1 configuration and applicable errata.
- Exact MAX86141 LED pulse currents, wavelengths, optical geometry and sampling profile.
- Exact IMU operating mode, ODR, FIFO and wake-on-motion profile.
- Whether optical link/IrDA or BLE is used in the deployed product and its traffic profile.
- Storage technology, flash atomicity/endurance and journaling strategy.
- Battery chemistry, cell/pack vendor, capacity, internal resistance, protection thresholds, temperature limits and aging profile.
- Charger/PMIC, regulator rails, efficiency curves, dropout, transient response and quiescent current.
- Always-on supervisor coverage and current in every sleep/clock state.
- Alert actuator and display selection/current.
- Required shift profile, duty cycles, margin and acceptable degraded operating duration.
- Helmet model, approved accessories, mounting, cable route, mass distribution and thermal environment.

No numeric battery runtime, low-battery percentage, warning voltage, regulator threshold, sample-rate adaptation, or thermal limit is selected in this ADR.

## 12. Consequences and follow-up

- Issue #79 must record exact board/sensor/link candidates and revision applicability. Any final power topology must be reconciled with that decision.
- Future firmware work must represent energy-degraded and power-failure states explicitly and preserve existing FAULT semantics.
- Future storage work must implement recoverable commits and power-interruption tests for the selected medium.
- Physical measurements and HIL remain behind the M4 dependency chain and actual hardware availability.
- Update NFR-05, HAZ-07, coverage, and acceptance records only when exact hardware and measurement evidence justify a change.
- The M4 task remains DOCUMENTED until its dependency gates and acceptance evidence are satisfied.

## 13. References (accessed 2026-11-30)

1. Nordic Semiconductor, nRF52840 Product Specification, POWER — Power supply and linked regulator/current-consumption chapters. Online revision metadata was not pinned in the retrieved page; record the exact downloaded revision when a board is selected. https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/power.html
2. Nordic Semiconductor, nRF52840 Revision 1 Errata, anomaly 197, POWER: DCDC of REG0 not functional, and anomaly 242, NVMC operations during POFWARN cause the CPU to hang; both apply to the stated Revision 1 build codes. https://docs.nordicsemi.com/r/bundle/errata_nrf52840_rev1/page/err/nrf52840/rev1/latest/anomaly_840_197.html and https://docs.nordicsemi.com/r/bundle/errata_nrf52840_rev1/page/err/nrf52840/rev1/latest/anomaly_840_242.html
3. Analog Devices, MAX86140/MAX86141 Data Sheet, Rev. 5, 2023-08-24. https://www.analog.com/en/products/max86141.html
4. TDK InvenSense, ICM-42686-P Datasheet, DS-000348 Rev. 1.4, 2024-11-19. https://invensense.tdk.com/wp-content/uploads/documentation/ds-000348__icm-42686-p-datasheet.pdf
5. Texas Instruments, bq25120A Low Iq Highly Integrated Battery Charge Management Solution for Wearables and IoT, SLUSD08A Rev. A, May 2017, revised January 2018. https://www.ti.com/lit/ds/symlink/bq25120a.pdf
6. Raghunath, S. & Ghaffar, S. H., Developing an IoT-Enabled Smart Helmet for Worker Safety: Technical Feasibility and Business Model, Safety 2025, 11(3), 89. https://doi.org/10.3390/safety11030089
7. Merchán-Cruz, E. A. et al., Smart Safety Helmets with Integrated Vision Systems for Industrial Infrastructure Inspection: A Comprehensive Review of VSLAM-Enabled Technologies, Sensors 2025, 25(15), 4834. https://doi.org/10.3390/s25154834
