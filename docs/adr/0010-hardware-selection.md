# ADR 0010: Hardware candidate set and interface compatibility

- Status: ACCEPTED — PROTOTYPE CANDIDATE RECOMMENDATION; PHYSICAL ASSEMBLY NOT SELECTED
- Date: 2026-12-12
- Decision authority: owner-authorized engineering research under Issue #79 and ADR 0017
- Related: Issues #78–#81, #68, #80, #185; ADRs 0006, 0011, 0020, 0022, 0023
- Evidence class: DOCUMENTED DESIGN RESEARCH ONLY

## 1. Decision question and scope

Identify a revision-pinned development board and candidate PPG, IMU, optical-link, and power-interface components that can support the next controlled engineering evaluation. Compare interfaces, supply rails, electrical levels, timing, power, mechanical constraints, testability, and failure containment.

This ADR recommends a **prototype candidate set**, not a physically selected or procured assembly. It does not authorize purchase, fabrication, soldering, mounting, power-on, calibration, participant activity, or HIL. No board, sensor, transceiver, battery, regulator, connector, cable, or optical geometry is evidenced as physically present. Exact board serial, MCU silicon revision, component lots, assembly/BOM, and availability remain UNVERIFIED.

M4-ENTRY #78 is accepted. This permits the Issue #79 research decision. Physical activity remains behind the accepted hardware decision, exact assembly identity, and the M4-HIL procedure in #80.

## 1.1 Vendor-neutrality and replacement policy

The candidates below are a reversible reference profile, not exclusive project requirements. This ADR does not mandate Nordic, Analog Devices, TDK, Vishay, or any specific MCU, sensor, transceiver, board, or supplier. Any open implementation may add or replace hardware from another vendor or family if it satisfies the project-owned role contracts, electrical/power/mechanical constraints, licensing policy, and shared conformance/HIL evidence requirements.

Application and algorithm code must consume the vendor-neutral contracts in `crates/helmet-hal`; vendor register maps, SDKs, board pin maps, and device-specific quirks belong in optional driver/BSP implementations. Multiple implementations may coexist, including mixed-vendor assemblies. Replacements must expose their actual ranges, units, timing, noise, power, calibration and fault semantics rather than impersonating the reference component. See [Hardware platform and replaceability contract](../architecture/hardware-platforms.md).

The selected candidate set is therefore a convenient evaluation starting point only. It must never become a hard-coded whitelist or an architectural dependency.

## 2. Decision drivers

1. Preserve the existing nRF52840 firmware target and HAL boundary.
2. Expose enough GPIO, serial buses, debug, and current-measurement access for controlled laboratory bring-up.
3. Prefer sensor candidates already analyzed in ADR 0006; do not silently change their raw-data contracts.
4. Keep power rails and digital logic levels explicit; reject nominal-only compatibility assumptions.
5. Keep the optical link distinct from UART byte transport and the higher-level authenticated protocol in #68.
6. Prefer components with revision-pinned official datasheets and explicit lifecycle information.
7. Keep prototype development hardware separate from a helmet-ready or production board.
8. Do not infer physiological performance, safety, runtime, procurement availability, or product certification from datasheets.

## 3. Recommended prototype candidate set

### 3.1 Development board and MCU

**Preferred development platform:** Nordic Semiconductor nRF52840 DK, assembly/board number PCA10056, schematic revision 3.0.2 (2023-02-07), subject to physical revision/serial read-back.

The official DK guide describes it as a development platform for nRF52840 firmware, with GPIO connectors, Arduino-form-factor expansion, onboard SEGGER J-Link debug, virtual serial, and current-measurement access. The guide documents multiple supply paths, including a fixed 3.0 V regulator domain and an external 1.7–3.6 V supply. This makes it useful for controlled firmware, interface, and current-measurement work.

The board is **not** a production/helmet board. Nordic specifies room-temperature use from 0 °C to +40 °C and skilled-person laboratory handling. It is not mechanically or environmentally qualified for attachment to protective headgear. Do not mount it on a helmet or represent it as a wearable assembly.

Exact silicon revision/build code is not determined by the public board schematic and must be read from the actual board/device before HIL. The DK connector guide also documents default pin conflicts: crystal, interface UART, NFC, buttons/LEDs, and external memory consume several GPIOs. Final pin mapping must be checked against the exact board revision and solder-bridge configuration.

### 3.2 PPG optical front-end

**Preferred candidate:** Analog Devices MAX86141, ordering model MAX86141ENP+ (WLP), Data Sheet Rev. 5 (document 19-100051; 2023-07; product page accessed 2026-12-12).

Source-backed characteristics:
- Two optical readout channels can operate simultaneously.
- 19-bit charge-integrating ADC and three programmable LED drivers.
- SPI-compatible host interface and 128-word FIFO.
- Main analog/digital rails: 1.7–2.0 V operating range (nominal 1.8 V).
- LED-driver rail: 3.1–5.5 V.
- SPI SDO output-high minimum is VDD − 0.4 V; at the 1.8 V nominal rail this is 1.4 V. The nRF52840 GPIO input-high threshold is 0.7 × VDD; on the DK's nominal 3.0 V domain that is 2.1 V. Therefore MAX86141 SDO cannot be assumed to directly satisfy the nRF52840 input-high requirement. A dual-supply level translator (or a separately justified common-voltage interface) is required for the return path. Use a translator for the full SPI/control interface unless a pin-by-pin electrical analysis proves a safe simpler arrangement.
- The WLP device is not a finished optical module. External LED/photodiode selection, optical stack, mechanical placement, shielding, contact, and calibration are separate unresolved decisions.

Retain MAX30102 (Analog Devices Data Sheet 19-7740 Rev. 1, 2018-10) as a lower-complexity alternative. It integrates red/IR LEDs, photodetector, optical elements, and cover glass and uses I²C, but offers less freedom to tailor the optical geometry. Its supply and logic compatibility must be rechecked against its exact datasheet before a board design.

No sample rate, LED current, wavelength, gain, contact pressure, optical placement, or calibration value is selected by this ADR.

### 3.3 Six-axis IMU

**Preferred candidate:** TDK InvenSense ICM-42686-P, Data Sheet DS-000348 Rev. 1.4 (2024-11-19), 2.5 × 3 mm 14-pin LGA.

Source-backed characteristics:
- Three-axis accelerometer and three-axis gyroscope.
- Accelerometer full-scale up to ±32 g and gyroscope full-scale up to ±4000 dps.
- SPI up to 24 MHz, I²C up to 1 MHz, I3C up to 12.5 MHz.
- 2 kB FIFO and programmable interrupts.
- VDD and VDDIO operating ranges are 1.71–3.6 V; the separate VDDIO domain permits a candidate 3.0 V digital interface with the nRF52840 DK while the sensor supply remains within its datasheet range.
- Low-noise six-axis mode current is 0.70 mA typical; this is a mode-specific datasheet figure, not a system power budget.

Retain Bosch BMI270 (BST-BMI270-DS000-08 Rev. 1.6, 2026-03) and ST LSM6DSOX (DS12814 Rev. 4, 2024-06) as alternatives. BMI270 is the lower-power option in the compared candidate set but has ±16 g / ±2000 dps full-scale ranges; LSM6DSOX offers a larger FIFO and embedded functions but also has ±16 g / ±2000 dps ranges. These parts are not drop-in substitutes: a change requires driver, configuration, saturation, and algorithm-contract revalidation.

The ±32 g range is not asserted sufficient for every impact scenario. No mounting transform, ODR, filter, calibration, or threshold is selected.

### 3.4 Optical data link

**Candidate transceiver:** Vishay TFBS4711, document 82633 Rev. 3.9 (2024-04-10).

Source-backed characteristics:
- IrDA SIR physical-layer transceiver module, 9.6–115.2 kbit/s.
- VCC1 and VCC2 operating range: 2.4–5.5 V.
- TXD input-high threshold: VCC1 − 0.5 V.
- RXD output-high minimum: 0.8 × VCC1.
- RXD pulse width: 1.7–3.0 µs for the specified input condition; leading-edge stochastic jitter up to 350 ns.
- The device's TXD/RXD signals are pulse-shaped physical-layer signals, not ordinary UART byte-level signals.

At a nominal shared 3.0 V rail, nRF52840 standard-drive output-high minimum is VDD − 0.4 V = 2.6 V, while TFBS4711 TXD requires at least 2.5 V. This is only 0.1 V nominal guaranteed-level margin before board rail tolerance, loading, and wiring effects. TFBS4711 RXD high minimum is 2.4 V while the nRF52840 input-high minimum at 3.0 V is 2.1 V. This is a datasheet screening comparison only; it is not board-level qualification. A level translator/buffer with partial-power-down isolation is preferred unless measured rail tolerances and loading prove adequate margin. Prevent back-powering when either device is unpowered.

Direct UARTE-to-TFBS4711 wiring is rejected. ADR 0011 prefers native nRF52840 TIMER/GPIOTE/PPI for prototype evaluation, but its RX capture capacity, CPU load, timing, and error recovery remain unverified. External encoder/decoder candidates MCP2122 and TIR1000 have documented clock, pulse-width, and logic-domain questions in ADR 0011; neither is selected. BLE using the nRF52840 radio is the lower-component alternative if the optical link is not a hard system requirement, but it changes the link threat model and does not replace the application protocol in #68.

The TFBS4711 is a candidate only. No optical range, bit-error rate, sunlight tolerance, latency, or safety result is claimed.

### 3.5 Power and interconnect

No battery chemistry, cell/pack, charger, PMIC, regulator, supervisor, connector, harness, or helmet mounting system is selected.

A laboratory candidate arrangement may use:
- the DK's documented 3.0 V domain for the nRF52840 and ICM-42686-P VDDIO, subject to board revision and pin/power read-back;
- a separately regulated 1.8 V rail for MAX86141 VDD_ANA/VDD_DIG;
- a separately regulated rail within 3.1–5.5 V for MAX86141 VLED (3.3 V is a possible bench rail, not a selected product rail);
- level translation for MAX86141 SPI return/control signals;
- a separately checked TFBS4711 supply/logic path, including reset, shutdown, and one-sided power-loss behavior.

This is a voltage-domain sketch, not a complete schematic or power design. LED pulse load, inrush, regulator transient response, decoupling, battery protection, charging, brownout supervision, thermal behavior, and simultaneous-load margins remain unverified. ADR 0022's power-fail and persistence rules remain authoritative.

### 3.6 Candidate compatibility matrix

| Interface / item | Candidate relationship | Disposition |
|---|---|---|
| nRF52840 DK PCA10056 ↔ ICM-42686-P | SPI; ICM VDDIO supports 1.71–3.6 V | ELECTRICALLY PLAUSIBLE; exact pins, rail, board revision and driver not verified |
| nRF52840 DK ↔ MAX86141 | SPI; MAX core 1.7–2.0 V; SDO high min 1.4 V at 1.8 V; nRF input high min 2.1 V at 3.0 V | LEVEL TRANSLATION REQUIRED for return path; external 1.8 V and 3.1–5.5 V LED rails required |
| nRF52840 DK ↔ TFBS4711 | 3.0 V nominal candidate; narrow TXD high-level margin | CONDITIONAL; translator/buffer preferred pending rail/load/reset verification |
| nRF52840 UARTE ↔ TFBS4711 | UART byte waveform versus SIR pulse physical layer | REJECTED; use ADR 0011 controller path |
| nRF52840 TIMER/GPIOTE/PPI ↔ TFBS4711 | Native SIR timing/capture candidate | PROTOTYPE EVALUATION ONLY; CPU/capture and timing evidence pending |
| DK 3.0 V / external rails ↔ battery system | No cell/PMIC/supervisor selected | UNVERIFIED; no battery connection or runtime claim |
| DK ↔ helmet mechanical/PPE assembly | Development board not qualified for this use | NOT SELECTED; no helmet mounting or PPE claim |

## 4. Alternatives and trade-offs

| Subsystem | Preferred candidate | Alternative | Reason for preference / trade-off |
|---|---|---|---|
| MCU development | Nordic nRF52840 DK PCA10056 | Custom nRF52840 carrier/board | DK accelerates firmware/debug/current-measurement work; custom board is required for a compact final assembly but adds schematic, layout, power, and manufacturing validation |
| PPG | MAX86141ENP+ | MAX30102 | MAX86141 allows external optical geometry and dual readout; it requires WLP assembly, external optical parts, extra rails and level translation. MAX30102 is more integrated but less mechanically flexible |
| IMU | ICM-42686-P | BMI270 / LSM6DSOX | ICM's ±32 g / ±4000 dps ranges provide greater headroom in the candidate comparison; alternatives offer power/FIFO/embedded-feature trade-offs and require revalidation |
| Link | TFBS4711 with native SIR controller evaluation | BLE radio; or external SIR encoder after compatibility work | TFBS is a documented SIR module, but electrical margin and RX timing remain open. BLE reduces optical hardware but changes the threat model. External encoders introduce clock/pulse-width compatibility questions |
| Power | Separate regulated rails for prototype evaluation | Integrated wearable PMIC or discrete protected power path | No exact battery/load envelope exists; defer component choice until exact loads, peak current, safety, and brownout requirements can be measured |

## 5. Failure analysis and verification

| Failure mode | Observable effect | Required mitigation / recovery | Verification boundary |
|---|---|---|---|
| Wrong board/silicon revision | Pin map, power, errata or timing assumptions invalid | Record board assembly/revision and MCU marking before test; reject unknown identity | Physical identity read-back |
| MAX86141 rail or SPI-level mismatch | No response, corrupted reads, or electrical overstress | Verify 1.8 V core, 3.1–5.5 V LED rail, translator direction/enable, and power sequencing | Schematic review, scope/logic analyzer and HIL |
| PPG optical mismatch or ambient light | Saturation, low signal, motion/ambient artefact | Keep raw/status semantics; do not fabricate valid samples; separately design optical stack and reject unusable samples | Optical bench then approved human-study prerequisites; no claim from datasheet |
| IMU saturation/FIFO overflow | Clipped motion or lost samples | Preserve full-scale/configuration metadata, detect overflow, invalidate affected stream, recover explicitly | Driver fault injection and HIL |
| TFBS logic/power mismatch | Missed/false edges, back-powering, stuck TXD | Translator/isolation, safe reset defaults, verify rails and TXD inactive state | Electrical bench and HIL |
| SIR pulse loss/jitter/CPU overload | Truncated/corrupt frame or RX overrun | Bounded capture queue, explicit overrun/error counter, discard partial frame and resynchronize | Deterministic software tests and optical bench |
| Battery sag/brownout | Reset, interrupted persistence, loss of sensing | Follow ADR 0022; no final flash write after POFWARN; recoverable records and explicit interrupted-session state | Power analyzer, programmable supply and physical HIL |
| Thermal/mechanical/PPE interference | Out-of-range operation, poor fit, snag or altered protection | Do not mount DK on helmet; require separate enclosure, mass, cable, thermal and PPE assessment | Mechanical/environmental assessment and qualified external review |
| Part unavailability or revision change | Procurement or design cannot be reproduced | Check authorized supply channels and exact revision at procurement; re-run compatibility review after substitution | Supplier/owner procurement evidence; currently UNVERIFIED |

## 6. Implementation and acceptance sequence

1. Accept this source-backed candidate ADR under #79. No procurement or physical selection is implied.
2. Before any physical HIL, the operator must record the exact purchased/available board, serial, MCU marking, sensor part/revision/lot, link part/revision, schematic/BOM, and actual power/interface configuration. Unknowns remain UNVERIFIED.
3. Resolve the MAX86141 level translator, 1.8 V core rail, VLED rail, and TFBS4711 logic/reset isolation in a reviewed schematic before connecting devices.
4. Bind the exact PPG/IMU parts to reviewed sensor contracts under `contracts/sensors/`; do not set sample rates, LED currents, filters, or calibration by inference.
5. Complete software driver adapters and host conformance tests under #80 only against the reviewed contracts; host/simulator tests remain SOFTWARE evidence.
6. After exact hardware identity and safe procedure are available, execute the physical bring-up/HIL matrix in `hil/bring-up-checklist.md` and publish a manifest that binds hardware, firmware, instruments, calibration, procedure, environment, outcomes, and hashes.
7. Close #81 only when the exact physical HIL evidence and canonical M4 reconciliation pass. M5 entry #82 remains dependent on #81.

## 7. Explicit non-decisions and UNVERIFIED items

- Actual ownership, possession, purchase, stock, price, lead time, supplier, and lot of any candidate.
- Actual PCA10056 board revision/serial and nRF52840 silicon revision/build code.
- Whether PCA10056 is physically available to the project.
- Final production/helmet board, PCB, BOM, connector, wiring, enclosure, and mounting.
- Exact MAX86141 LEDs, photodiodes, optical geometry, contact site, shielding, calibration, and sample profile.
- Exact IMU ODR, full-scale operating configuration, mounting transform, calibration, and mechanical coupling.
- Exact level translator/buffer part number and reset/power-off isolation.
- Exact TFBS4711 controller, timing implementation, optical alignment, frame profile, and power/logic qualification.
- Battery chemistry/pack, PMIC/charger, regulators, supervisor, thresholds, power budget, and runtime.
- Physical sensor driver existence/conformance, optical link range/BER, environmental robustness, PPE suitability, physiological performance, safety, regulatory status, and product readiness.

A datasheet-backed candidate is not a selected component. A development board is not a helmet product. A simulated or software test is not physical HIL. No medical, physiological, safety, regulatory, or production claim is made.

## 8. Source register (official sources; accessed 2026-12-12)

1. Nordic Semiconductor, *nRF52840 DK Hardware User Guide*, online documentation (current HTML; version/revision of the live HTML is not pinned). Board platform capabilities, connectors, power-source options, and environmental notices: https://docs.nordicsemi.com/r/bundle/ug_nrf52840_dk/page/ug/dk/intro.html ; connector interface: https://docs.nordicsemi.com/r/bundle/ug_nrf52840_dk/page/ug/dk/connector_if.html ; power supply: https://docs.nordicsemi.com/r/bundle/ug_nrf52840_dk/page/ug/dk/hw_power_supply.html ; environmental notices: https://docs.nordicsemi.com/r/bundle/ug_nrf52840_dk/page/ug/dk/notices.html
2. Nordic Semiconductor, *nRF52840 Development Board (PCA10056) schematic*, PCB assembly revision 3.0.2, 2023-02-07: https://devzone.nordicsemi.com/cfs-file/__key/communityserver-discussions-components-files/4/nRF52840DK_5F00_3_5F00_0_5F00_2_5F00_pca10056_5F00_schematic.pdf
3. Nordic Semiconductor, *nRF52840 Product Specification*, GPIO electrical specification (online specification accessed 2026-12-12): https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/gpio.html
4. Analog Devices, *MAX86140/MAX86141 Data Sheet*, Rev. 5, document 19-100051, 2023-07; product page lists Rev. 5 dated 2023-08-24: https://www.analog.com/media/en/technical-documentation/data-sheets/max86140-max86141.pdf ; https://www.analog.com/en/products/max86141.html
5. Analog Devices, *MAX30102 Data Sheet*, document 19-7740, Rev. 1, 2018-10: https://www.analog.com/media/en/technical-documentation/data-sheets/max30102.pdf
6. TDK InvenSense, *ICM-42686-P Data Sheet*, DS-000348 Rev. 1.4, 2024-11-19: https://invensense.tdk.com/wp-content/uploads/documentation/ds-000348__icm-42686-p-datasheet.pdf
7. Bosch Sensortec, *BMI270 Data Sheet*, BST-BMI270-DS000-08, Rev. 1.6, 2026-03: https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmi270-ds000.PDF
8. STMicroelectronics, *LSM6DSOX Data Sheet*, DS12814 Rev. 4, 2024-06: https://www.st.com/resource/en/datasheet/dm00557899.pdf
9. Vishay Semiconductors, *TFBS4711 Infrared Transceiver Module*, document 82633 Rev. 3.9, 2024-04-10: https://www.vishay.com/docs/82633/tfbs4711.pdf
10. Texas Instruments, *bq25120A Low Iq Highly Integrated Battery Charge Management Solution for Wearables and IoT*, SLUSD08A Rev. A, 2017-05, revised 2018-01; cited only as an architecture example, not a selected component: https://www.ti.com/lit/ds/symlink/bq25120a.pdf

## 9. Decision summary

Use the nRF52840 DK PCA10056 as the preferred **laboratory development platform candidate**, MAX86141ENP+ as the preferred **optical AFE candidate**, ICM-42686-P as the preferred **IMU candidate**, and TFBS4711 as a **conditional optical-link candidate** subject to the controller and electrical work in ADR 0011.

Do not describe this set as physically selected, procured, installed, calibrated, HIL-verified, helmet-compatible, or production-ready. M4-HIL #80 and M4-GATE #81 remain open until actual hardware identity and physical evidence exist.
