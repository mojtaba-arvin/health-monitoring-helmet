# ADR 0010 — Physical hardware and link candidate assessment

- **Status:** PROPOSED — bench-development candidate stack; no production hardware or procurement selection
- **Date:** 2026-11-30
- **Issue:** #79
- **Initial evidence access date:** 2026-11-30
- **Last official-source recheck:** 2026-12-06
- **Decision authority:** evidence-backed engineering research under ADR 0017; purchasing and physical bring-up remain separately authorized activities

## 1. Decision summary

Recommend the following **candidate stack for a future, controlled bench prototype only**:

| Role | Candidate | Disposition |
|---|---|---|
| MCU development platform | Nordic nRF52840 DK, PCA10056 v1.0.0 | Preferred bench/debug platform; not a wearable/production board |
| Optical AFE | Analog Devices MAX86141, datasheet Rev. 5 (2023-08-24) | Retain preferred optical AFE candidate from ADR 0006; requires a custom carrier/optical assembly |
| IMU | TDK InvenSense ICM-42686-P, DS-000348 Rev. 1.4 | Retain preferred IMU candidate from ADR 0006 |
| IR transceiver | Vishay TFBS4711, datasheet Rev. 3.9 (2024-04-10) | Candidate only; electrical and pulse-interface integration is not yet demonstrated |

This is a research recommendation, **not** a final compatible BOM. A material interface gap exists between a 1.8 V sensor/MCU domain and the TFBS4711's 2.4–5.5 V supply/logic domain. The TFBS4711 is an IrDA SIR optical transceiver, not a transparent asynchronous-UART bridge: its TXD/RXD pulse behavior requires an IrDA SIR encoder/decoder or a verified timer/GPIO implementation. These two issues prevent claiming a directly compatible stack.

No exact sensor placement, optical geometry, sample rate, power budget, radio/link policy, battery, pin mapping, PCB, or production board is selected. No order, spend, assembly, human test, or physical test is authorized by this ADR.

## 2. MCU development board — Nordic nRF52840 DK

The official Nordic User Guide identifies the board as **PCA10056 v1.0.0**, document 4440_050 revision 1.2 (2018-09-05). It provides an onboard programming/debug interface, USB virtual COM, GPIO connectors, external supply options, and current-measurement provisions.

Relevant board facts:
- External supply at P21 supports 1.7–3.6 V; the nRF52840 VDD domain itself is 1.7–3.6 V.
- The board also has a 5 V boost domain when powered from supported 5 V/USB/Li-Po inputs; do not assume P21 alone provides the 5 V rail.
- Its power-source switches and current-measurement connector can support controlled firmware power profiling, provided the board is configured exactly as the guide requires.
- The guide warns about powering different domains and recommends isolation for low-current measurements. The development kit's interface MCU, LEDs, external memory, regulators, and analog switches are not representative of a future custom helmet board.

**Recommendation:** use PCA10056 only as a debug/firmware evaluation host after M2 entry and applicable hardware authorization. It is not mechanically or electrically established as a helmet-fit board, and it does not solve the sensor carrier or IR interface.

Source: Nordic Semiconductor, *nRF52840 Development Kit User Guide*, PCA10056 v1.0.0, document 4440_050 v1.2 (2018-09-05): https://infocenter.nordicsemi.com/pdf/nRF52840_DK_User_Guide_v1.2.pdf

## 3. Sensor component compatibility

### 3.1 Optical AFE — MAX86141

ADI's product page identifies MAX86141 as **PRODUCTION** and links the MAX86140/MAX86141 datasheet Rev. 5 dated 2023-08-24. The device provides two simultaneous optical readout channels, three programmable LED current drivers, a 19-bit charge-integrating ADC, a 128-word FIFO, and SPI.

Electrical/integration facts:
- Main supply: 1.8 V.
- LED-driver supply: 3.1–5.5 V.
- WLP package: 2.048 × 1.848 mm, 5 × 4 array, 0.4 mm ball pitch.
- ADI's product page currently lists the orderable models MAX86141ENP+ and MAX86141ENP+T as PRODUCTION; the tray/tape-and-reel packaging choice is intentionally not selected.
- The split supply means it cannot be treated as a single-rail 1.8 V sensor.
- The WLP requires a suitably capable PCB assembly process and a custom carrier/optical layout; it is not a casual through-hole/header breakout.
- Datasheet feature claims do not validate forehead/temple placement, skin contact, ambient-light behavior in the helmet, motion artefact, or physiological accuracy.

**Disposition:** retain as the preferred PPG AFE candidate from ADR 0006, but require a carrier-board power/logic review and optical-mechanical design before integration. MAX30102 remains the simpler integrated-package fallback if its optical geometry suits a future approved location.

Sources:
- ADI MAX86141 product page (current lifecycle shown as PRODUCTION; accessed 2026-11-30): https://www.analog.com/en/products/max86141.html
- ADI, *MAX86140/MAX86141 Data Sheet*, Rev. 5 (2023-08-24): https://www.analog.com/media/en/technical-documentation/data-sheets/max86140-max86141.pdf

### 3.2 IMU — ICM-42686-P

TDK's product page identifies ICM-42686-P as **Production** and links datasheet DS-000348 version 1.4. The part provides selectable ±32 g accelerometer and ±4000 dps gyroscope ranges, FIFO, and host interfaces including SPI up to 24 MHz, I²C up to 1 MHz, and I3C up to 12.5 MHz. The product page lists a 0.70 mA six-axis low-noise-mode current figure.

The device's supply range and actual I/O levels, decoupling, package assembly, bus timing and interrupt wiring must be checked against the exact datasheet before assigning it to a 1.8 V or 3.0 V domain. The existence of a ±32 g range is not evidence that the final mounting will avoid saturation or that a fall detector is valid.

**Disposition:** retain as preferred IMU candidate from ADR 0006. A shared SPI bus with MAX86141 is architecturally plausible, but chip-select, data-ready, voltage-domain, timing and concurrent-DMA details remain to be designed and tested.

Sources:
- TDK InvenSense ICM-42686-P product page and version 1.4 document listing (accessed 2026-11-30): https://www.invensense.tdk.com/en-us/products/consumer/icm-42686-p
- TDK InvenSense, *ICM-42686-P Datasheet*, DS-000348 Rev. 1.4: https://invensense.tdk.com/wp-content/uploads/documentation/ds-000348__icm-42686-p-datasheet.pdf

## 4. IR link candidate — Vishay TFBS4711

Vishay's TFBS4711 datasheet is **Rev. 3.9, 2024-04-10**, document 82633. The product is an IrDA SIR infrared transceiver module:
- 9.6–115.2 kbit/s data rates.
- Listed link distance: 0 to at least 1 m under the specified IrDA conditions.
- Supply range: 2.4–5.5 V.
- Typical idle receive current: 70 µA (datasheet table gives 40 µA minimum, 70 µA typical, 150 µA maximum under stated conditions).
- RXD output pulse width is 1.7–3 µs for input optical pulses longer than 1.2 µs; nominal 2.2 µs. Receiver output pulse duration is independent of the input pulse duration.
- TXD controls the optical emitter; pulse width and optical output are bounded by the datasheet timing tables.
- The module includes an IR emitter, PIN photodiode and control IC. Its IrDA physical-layer compliance does not establish suitability for a helmet's actual geometry or ambient-light conditions.

**Critical integration finding:** the nRF52840 UARTE produces/consumes asynchronous UART bit streams; the TFBS4711 is specified as an IrDA SIR transceiver with pulse-shaped TXD/RXD behavior. Do not wire it directly to UARTE and assume a transparent UART link. A SIR encoder/decoder, timer/GPIOTE capture-and-pulse generation implementation, or an independently verified controller solution is required. In addition, the transceiver supply/logic domain is 2.4–5.5 V, so a 1.8 V nRF/sensor domain requires a level-compatibility design; at the 2.4 V minimum supply, the specified TXD high threshold is VCC1 − 0.5 V (1.9 V), which a 1.8 V GPIO output is not guaranteed to meet. RXD output voltage follows VCC1, so over-voltage into a 1.8 V MCU domain must also be prevented.

**Disposition:** keep TFBS4711 as a research candidate, not selected. Resolve SIR encode/decode, level translation, power rail, optical window/alignment, bidirectional geometry, line-of-sight, ambient-light, contamination, and packet-error behavior before deciding whether it fits. The stated 1 m IrDA distance is a datasheet condition, not a guaranteed helmet-to-gateway operating range.

Sources:
- Vishay TFBS4711 product page: https://www.vishay.com/en/product/82633/
- Vishay, *TFBS4711 Infrared Transceiver Module (SIR, 115.2 kbit/s) Datasheet*, document 82633 Rev. 3.9 (2024-04-10): https://www.vishay.com/doc?82633=

## 5. Cross-component integration risks

| Boundary | Evidence | Consequence / next work |
|---|---|---|
| MCU + MAX86141 | nRF52840 can operate in 1.7–3.6 V domain; MAX86141 requires 1.8 V main plus 3.1–5.5 V LED rail | Define separate regulated rails, sequencing, decoupling, and logic-level assumptions; do not infer a 5 V rail from P21 |
| MCU + ICM-42686-P | IMU supports SPI; exact rail/I/O configuration must follow DS-000348 | Verify exact supply/I/O constraints, SPI mode/timing, chip select and data-ready; no pin map yet |
| MAX86141 + ICM-42686-P | Both expose SPI host interfaces | Shared SPI is a candidate topology only; separate CS, bounded FIFO draining, timestamp capture and bus scheduling require a design/test |
| MCU + TFBS4711 | 1.8 V MCU/sensor domain versus 2.4–5.5 V transceiver domain; SIR pulse interface | Requires level translation and an SIR encoder/decoder; direct UARTE compatibility is not established |
| TFBS4711 + helmet geometry | IrDA 1 m link under datasheet conditions | Need physical window, alignment, obstruction, sunlight/ambient-light, motion, and error-rate characterization; no range claim |
| All components + helmet | No approved location, board, carrier, power budget or enclosure | Cannot claim physical compatibility, wearability, thermal suitability, battery life, or safety |

## 6. Alternatives and selection boundaries

- **MCU:** nRF52840 DK is the bench candidate because it aligns with ADR 0007's nRF52840 software/simulation candidate and has a documented debug/power-measurement platform. nRF52833 and nRF5340 remain alternatives; this ADR does not close the MCU selection question or supersede ADR 0007.
- **PPG:** MAX86141 remains preferred for flexible external optical geometry; MAX30102 remains fallback if its integrated optical package suits a future location. This is not a placement decision.
- **IMU:** ICM-42686-P remains preferred for its ±32 g range; BMI270 and LSM6DSOX remain lower-power/larger-FIFO alternatives per ADR 0006.
- **IR:** TFBS4711 is a candidate because it is a documented IrDA SIR module. Do not adopt it until SIR controller support and logic/power compatibility are designed. A custom LED/photodiode link is not selected; it would require separate optical/electrical design and characterization.

## 7. Required follow-up before a physical BOM

1. Reconcile ADR 0007's MCU candidate with the actual board target and M2/M3/M4 milestone sequence; record the exact board/SoC variant and revision if a physical unit is later obtained.
2. Produce a rail tree and logic-level matrix for nRF52840, MAX86141, ICM-42686-P and any IR transceiver. Include regulator tolerances, power sequencing, reset states, decoupling and unpowered-device backfeed checks.
3. Prove the MAX86141 carrier footprint/assembly process and define an optical stack only after the actual contact location and mechanical constraints are established.
4. Prototype or independently verify TFBS4711 IrDA SIR encoding/decoding with timer/GPIO hardware; characterize framing, pulse timing, clock tolerance, packet errors, loss, duplication and resynchronization.
5. Define optical window geometry, alignment tolerance, obstruction, ambient light, contamination, cleaning, and safe operating conditions. No human-wear test until applicable safety and external prerequisites are satisfied.
6. Confirm exact vendor/distributor orderable part numbers, lifecycle, authorized supply and traceability immediately before any procurement decision. Vendor lifecycle pages are not stock or delivery evidence.
7. Only after the above, prepare a board-level schematic/PCB proposal and a separate, authorized bring-up plan. No procurement or binding commitment is implied by this ADR.

## 8. Procurement, safety and evidence boundary

- Candidate research and engineering comparison: permitted.
- Purchasing, payment, accepting a binding supply contract, or placing an order: **not authorized by this ADR**; applicable purchasing authorization is still required.
- Physical assembly, soldering, optical exposure, battery work, and powered bring-up: not performed and not authorized by this document.
- Human-participant or worker-worn testing: not authorized; applicable ethics, consent, data-rights, legal/privacy and safety prerequisites remain mandatory.
- Hardware, optical-link, physiological, clinical, worker-safety and regulatory verification: **NOT RUN / UNVERIFIED**.
- Vendor pages show product lifecycle/technical documentation only; supply availability, distributor stock, lead time, counterfeit risk, and regional purchasing conditions are **UNVERIFIED**.

## 9. Decision record

- **Bench development platform recommendation:** nRF52840 DK PCA10056 v1.0.0 — candidate only.
- **PPG candidate:** MAX86141 Rev. 5 — carried forward from ADR 0006; custom carrier and dual-rail design required.
- **IMU candidate:** ICM-42686-P DS-000348 Rev. 1.4 — carried forward from ADR 0006; electrical and bus integration still to be verified.
- **IR candidate:** TFBS4711 Rev. 3.9 — not selected; SIR controller and logic-level issues unresolved.
- **Production/helmet board:** NOT SELECTED.
- **Physical sensors/revisions installed:** NONE VERIFIED.
- **Procurement:** NOT AUTHORIZED.
- **Physical/HIL validation:** NOT RUN.
- **Implementation admission:** subject to M4-ENTRY and the actual M1–M3 dependency chain; this research does not bypass milestone gates.

## 10. Source register

The original review was performed on 2026-11-30. Official source pages and document revisions were rechecked on 2026-12-06. Vendor lifecycle status is not distributor stock, regional availability, or procurement approval.

| Source | Exact revision/version | Evidence used |
|---|---|---|
| Nordic nRF52840 DK User Guide | PCA10056 v1.0.0; document 4440_050 v1.2, 2018-09-05; rechecked 2026-12-06 | Board development/debug features, supply options, current measurement |
| ADI MAX86140/MAX86141 datasheet | Rev. 5, 2023-08-24; rechecked 2026-12-06 | Dual rails, SPI, optical AFE, WLP package |
| ADI MAX86141 product page | MAX86141ENP+ and MAX86141ENP+T displayed as PRODUCTION; rechecked 2026-12-06 | Product lifecycle, orderable model names and latest listed datasheet; not stock confirmation |
| TDK InvenSense ICM-42686-P datasheet | DS-000348 Rev. 1.4, Rev. Date 2024-11-19; rechecked 2026-12-06 | IMU range, interfaces, electrical constraints |
| TDK InvenSense ICM-42686-P product page | Lifecycle displayed Production; rechecked 2026-12-06 | Current product information and datasheet version; not stock confirmation |
| Vishay TFBS4711 datasheet | Document 82633 Rev. 3.9, 2024-04-10; rechecked 2026-12-06 | IrDA SIR rate, distance conditions, voltage, current, pulse behavior |
| Vishay TFBS4711 product page | Rechecked 2026-12-06 | Product documentation and orderable variants; not regional stock confirmation |

This ADR is a candidate assessment, not an approved production design. No numeric system-level performance, battery, optical range, sampling, accuracy or safety claim is made.


## 11. Research acceptance evidence

| Issue criterion | Document evidence | Boundary |
|---|---|---|
| `test_board_and_sensor_revisions_recorded` | PCA10056 v1.0.0; MAX86141 datasheet Rev. 5 and orderable model names; ICM-42686-P DS-000348 Rev. 1.4; TFBS4711 document 82633 Rev. 3.9 | Records candidate/document revisions only; no physical unit or installed component revision is verified |
| `test_procurement_authorization_boundary` | Section 8 explicitly prohibits treating this ADR as purchase, payment, assembly, powered bring-up, or human-test authorization | No procurement, commitment, physical build, or human test was performed or authorized |

This table records document-level research coverage only. It is not a test-run report, a hardware compatibility acceptance, or a procurement decision.
