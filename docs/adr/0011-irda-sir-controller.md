# ADR 0011: IrDA SIR controller and TFBS4711 signal compatibility

- Status: CONDITIONAL DECISION — DIRECT UARTE REJECTED; NATIVE TIMER/GPIOTE/PPI PATH PREFERRED FOR PROTOTYPE EVALUATION
- Date: 2026-11-30
- Related: Issue #185, Issue #79 / M4-HARDWARE, Issue #68 / M2-PROTO-DECISION, Issue #189 / ADR 0022, Issue #80 / M4-HIL
- Candidate transceiver: Vishay TFBS4711, datasheet Rev. 3.9 (2024-04-10); NOT SELECTED
- Candidate MCU: Nordic nRF52840, Product Specification Rev. 1.11 (2024-10); exact board/silicon NOT SELECTED

## 1. Context and scope

Issue #79 identified the TFBS4711 as a possible optical transceiver. It is an IrDA SIR 115.2 kbit/s transceiver module, not a UART-to-IrDA encoder/decoder. Its TXD and RXD pins carry pulse-shaped physical-layer signals. Connecting them directly to an ordinary UART is not a valid SIR implementation.

This ADR records one conditional controller execution path and its electrical/timing constraints. It does not select the TFBS4711, establish a physical link, claim optical range/BER/latency, define the higher-layer wire protocol, authorize procurement, or claim firmware implementation. The M2 protocol contract in #68 is a required software input; candidate research #79 is informative only and is not a dependency. This ADR is not a project-wide MCU, controller, transceiver, or link mandate; alternative profiles may use different implementations behind the same project-owned link contract.

## 2. Source-pinned device facts

### 2.1 Vishay TFBS4711 — Rev. 3.9, 2024-04-10, document 82633

The datasheet specifies:
- SIR data rates through 115.2 kbit/s.
- VCC1 operating range 2.4–5.5 V; VCC2 (IRED anode) also has a 2.4–5.5 V operating range.
- TXD is a Schmitt-trigger input. TXD high transmits while SD is low. TXD high input threshold is VCC1 − 0.5 V; low input maximum is 0.4 V.
- For input pulses with 1.6 µs < tTXD < 23 µs, optical output pulse duration is tTXD ± 0.15 µs.
- RXD is edge-triggered by the rising edge of the optical input. RXD output pulse duration is independent of optical input pulse duration.
- RXD output pulse width is 1.7 µs minimum, 2.2 µs typical, 3.0 µs maximum for optical input pulses longer than 1.2 µs. Leading-edge stochastic jitter is specified up to 350 ns.
- RXD output high is at least 0.8 × VCC1. RXD is a push-pull output and mirrors the transmit signal while transmitting.
- TXD held high for longer than 100 µs activates an on-chip protection circuit that disables the LED driver.
- IRED current limiting is 200 mA minimum, 300 mA typical and 430 mA maximum without an external current-limiting resistor. The datasheet reports 0.6 mA typical / 2 mA maximum average dynamic VCC1 supply current for 300 mA IRED and 20% duty cycle. These are device test conditions, not the product's measured optical-link power.
- The recommended application circuit includes C1 = 4.7 µF at the IRED supply, C2 = 0.1 µF ceramic at VCC1, and R2 = 47 Ω; R1 is optional and depends on desired IRED current. The datasheet explains that C1 buffers the supply and reduces supply-line inductance.
- Operating ambient range is −25 °C to +85 °C.
- The datasheet's eye-safety table classifies the transceiver under its stated standards and conditions. This is not a product/helmet certification or a system-level exposure assessment.

Sources:
- Vishay TFBS4711 Rev. 3.9, 2024-04-10, document 82633: https://www.vishay.com/docs/82633/tfbs4711.pdf

### 2.2 Nordic nRF52840 — Product Specification Rev. 1.11, October 2024

Relevant documented capabilities:
- UARTE is a conventional full-duplex asynchronous UART with EasyDMA, configurable parity/stop bits and rates up to 1 Mbps. It transfers UART bytes; it does not generate or decode IrDA SIR pulse coding.
- The UARTE BAUDRATE table gives an actual rate of 115,942 baud for the 115,200 setting (+0.64%). The actual rate depends on HFCLK accuracy; Nordic states that the external crystal oscillator must be enabled for sufficient clock accuracy for stable serial communication.
- TIMER runs from the 16 MHz clock with a prescaler. At prescaler 0, one timer tick is 62.5 ns. TIMER supports capture/compare registers and PPI-triggered tasks.
- GPIOTE supports GPIO edge events and task-driven output changes; the nRF52840 has eight GPIOTE channels.
- PPI connects peripheral events to peripheral tasks independently of CPU execution. PPI endpoints are synchronized to 16 MHz; synchronous events are delayed by one clock period and asynchronous events by up to one clock period.
- TIMER0–2 have four CC registers each; TIMER3–4 have six each. TIMER capture copies the counter value to a CC register when its capture task is triggered. There is no general-purpose TIMER capture FIFO or EasyDMA capture ring buffer specified here.

Sources:
- Nordic nRF52840 Product Specification, Revision history (Rev. 1.11): https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/rev_history.html
- UARTE: https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/uarte.html
- TIMER: https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/timer.html
- GPIOTE: https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/gpiote.html
- PPI: https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/ppi.html
- GPIO electrical specification: https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/gpio.html

### 2.3 Logic-domain compatibility

Nordic nRF52840 GPIO electrical specifications give:
- Input-high minimum: 0.7 × VDD; specified maximum input level is VDD.
- Standard-drive output-high minimum: VDD − 0.4 V for VDD ≥ 1.7 V.

Vishay TFBS4711 gives:
- TXD input-high minimum: VCC1 − 0.5 V.
- RXD output-high minimum: 0.8 × VCC1.

Therefore:
- At nRF VDD = 1.8 V and TFBS VCC1 = 2.4 V, nRF TXD output-high minimum is 1.4 V while TFBS TXD requires at least 1.9 V. Direct TXD is not guaranteed. TFBS RXD output-high minimum is 1.92 V, above the nRF GPIO specified input range of 1.8 V. Direct RXD is not a valid guaranteed interface.
- A common 2.4 V rail is potentially compatible on paper: nRF output-high minimum 2.0 V versus TFBS TXD high minimum 1.9 V; TFBS RXD high minimum 1.92 V versus nRF input-high minimum 1.68 V and maximum VDD 2.4 V.
- A common 3.3 V rail is also potentially compatible on paper: nRF output-high minimum 2.9 V versus TFBS TXD high minimum 2.8 V; TFBS RXD high minimum 2.64 V versus nRF input-high minimum 2.31 V and maximum VDD 3.3 V.
- If VCC1 is raised above the nRF VDD, or if the rails differ, a level translator/buffer with documented partial-power-down behavior is required. Do not allow the transceiver to back-power an unpowered MCU through RXD or other signal pins.

The common-rail calculations are screening comparisons using the datasheet minimums, not board-level qualification. Output loading, rail tolerance, reset sequencing, and the final board must be verified.

## 3. Why direct UARTE is rejected

IrDA SIR represents each UART bit with an optical pulse for a zero and no pulse for a one. At 115.2 kbit/s:
- Bit period = 1 / 115,200 = approximately 8.6806 µs.
- Nominal SIR pulse duration = 3/16 of the bit period = approximately 1.63 µs.
- The pulse is positioned within the bit cell; the TI TIR1000 timing diagram places it from the seventh through tenth 16XCLK cycles, not as a full-width UART data bit.

TFBS4711 TXD expects a short high pulse and forwards its width to the optical output within the stated tolerance. A normal UARTE TX waveform contains full-width UART start/data/stop bits, not a 3/16 SIR pulse. Sending UART bytes directly would therefore create incorrect optical pulse widths and may hold TXD high far longer than the intended SIR pulse. On receive, TFBS4711 RXD produces short pulses of 1.7–3.0 µs, not the full-width start/data/stop waveform expected by UARTE. UARTE cannot directly demodulate these pulses.

Conclusion: UARTE may be used as the host-byte interface behind a dedicated SIR encoder/decoder. It must not be wired directly to TFBS4711 and described as an IrDA SIR controller.

## 4. Candidate implementation paths

### A. Native nRF52840 TIMER + GPIOTE + PPI adapter — preferred for prototype evaluation

TX:
- Use a 16 MHz TIMER timebase (62.5 ns/tick), TIMER compare events, PPI and GPIOTE SET/CLR tasks to generate TXD pulses without CPU edge timing.
- A 26-tick pulse is 1.625 µs, within the TFBS4711 TXD input range (>1.6 µs and <23 µs) and close to the 1.63 µs nominal SIR pulse.
- A 139-tick bit period is 8.6875 µs, corresponding to approximately 115,108 bit/s (about −0.08% from 115,200). A 26-tick pulse placed from approximately tick 61 to tick 87 is near the 7/16-to-10/16 position shown in the dedicated-controller SIR timing diagram. These are arithmetic starting points, not verified firmware timings.
- Use the crystal-derived HFCLK. Do not rely on the internal RC clock for an unqualified long frame or timing claim.

RX:
- Use GPIOTE to detect the active RXD pulse edge and PPI to trigger a TIMER capture. Decode pulse presence/bit-cell timing from edge timestamps; do not assume TFBS RXD pulse width equals the transmitted optical pulse width.
- TFBS4711's specified 1.7–3.0 µs output pulse width and up-to-350 ns leading-edge jitter must be accommodated. The receiver's 50–150 µs latency is a device delay; packet timing must synchronize on the received start pulse rather than assume zero latency.
- TIMER has only four or six CC capture/compare registers and no specified capture DMA/FIFO. A bounded ISR/ring-buffer strategy is required to copy captures before the next event overwrites a CC register. Worst-case pulse rate, interrupt latency, queue depth, and overflow handling must be proven.
- The CPU must not silently lose a pulse or continue a truncated frame. On capture overrun, malformed pulse, timing-window violation, or frame timeout, discard the entire frame, increment an explicit error counter, return to a known idle state, and require a new valid start condition.

Advantages:
- No external 1.8432 MHz clock generator is required.
- Edge capture can tolerate the transceiver's specified pulse-width variation by using the leading edge and bounded timing windows.
- PPI/GPIOTE can generate TX pulses and capture edges with peripheral timing rather than CPU bit-banging.

Risks:
- The RX path still needs bounded software processing; no capture FIFO/DMA is documented for TIMER.
- CPU utilization under worst-case consecutive zero bits, radio/sensor interrupts, and simultaneous workloads is unmeasured.
- TIMER/PPI synchronization and crystal tolerance must be included in the timing budget.
- A firmware implementation, deterministic tests, and hardware capture are required before this path is accepted.

### B. External SIR encoder/decoder — fallback if native RX processing cannot meet bounded timing

#### Microchip MCP2122

Microchip MCP2122 datasheet DS20001894D (2024) documents:
- IrDA physical-layer encoder/decoder up to 115.2 kbaud.
- 1.63 µs transmit format at 115.2 kbaud.
- 1.8–5.5 V supply range and a low-power mode.
- An external 16XCLK input; at 115,200 baud it must be 1.8432 MHz.
- RXIR pulse-width specification at 115.2 kbaud is 1.41 µs minimum and 3 clock periods maximum (approximately 1.63 µs).

The TFBS4711 receiver output pulse width is specified as 1.7–3.0 µs. That is wider than the MCP2122's stated 115.2-kbaud RXIR maximum of three 16XCLK periods. Direct TFBS4711 RXD-to-MCP2122 RXIR compatibility is therefore NOT GUARANTEED by the retrieved specifications. A pulse-shaping stage or written vendor clarification plus hardware verification would be required. MCP2122's 1.8 V supply range does not eliminate the separate TFBS4711 2.4 V minimum supply/logic-domain problem.

Microchip product page currently reports MCP2122 status as In Production. The exact source SHA and component revision must be recorded if selected.

Sources:
- Microchip MCP2122 datasheet DS20001894D: https://ww1.microchip.com/downloads/aemDocuments/documents/APID/ProductDocuments/DataSheets/MCP2122-Data-Sheet-DS20001894.pdf
- Microchip MCP2122 product page: https://www.microchip.com/en-us/product/MCP2122

#### Texas Instruments TIR1000/TIR1000I

TI datasheet SLLS228G (December 1995, revised August 2015) documents:
- SIR encoding/decoding up to 115.2 kbit/s.
- 2.7–5.5 V supply.
- 16XCLK at 1.8432 MHz for 115.2 kbit/s.
- Negative or positive receive pulse support.
- Edge-based receive decoding and a UART-facing U_TXD/U_RXD interface.

It is a viable controller-class fallback, but the nRF52840 at 1.8 V cannot directly share its supply/logic domain. The TFBS4711 RXD pulse-width range is not explicitly bounded against every TIR1000 receiver condition in the retrieved datasheet. Compatibility must be established with the exact waveform and a test fixture; do not infer it from both parts being IrDA/SIR devices.

TI product page currently reports TIR1000 as ACTIVE.

Sources:
- TI TIR1000/TIR1000I datasheet SLLS228G Rev. G: https://www.ti.com/lit/ds/symlink/tir1000.pdf
- TI TIR1000 product page: https://www.ti.com/product/TIR1000

### C. Direct UARTE-to-TFBS4711

Rejected. It lacks SIR pulse encoding and decoding and has unresolved voltage compatibility. No implementation or test should use this wiring as a functional IrDA link.

## 5. Conditional architecture decision

For the nRF52840 + TFBS4711 candidate, use native TIMER/GPIOTE/PPI as the preferred prototype-evaluation path, not as an accepted implementation. It avoids the external controller's 16XCLK source and can decode TFBS4711 RXD by timestamping pulse edges rather than assuming a fixed width. Before admission, prove:
- TX pulse position/width and bit-cell error against the exact SIR timing requirements;
- RX edge timestamp capture under the worst pulse density and concurrent system load;
- bounded ISR execution time, ring-buffer capacity, and explicit overrun behavior;
- timing across the exact crystal tolerance, temperature, supply and silicon revision;
- level compatibility and reset/unpowered behavior on the selected board.

If native RX capture cannot meet the measured CPU/latency budget, evaluate TIR1000 or MCP2122 with the necessary 16XCLK source, logic translation, and receiver pulse conditioning. MCP2122 must not be wired directly to TFBS4711 RXD at 115.2 kbit/s without resolving the specified pulse-width mismatch.

No final controller or transceiver is selected until Issue #79 records the board/link candidates and Issue #68 records the higher-layer protocol. A physical controller does not define packet authentication, replay protection, sequence numbers, or data integrity; those remain in the M2 protocol contract.

## 6. Bounded adapter contract

The eventual adapter shall expose only bounded operations:
- initialize with an explicit baud/clock configuration and validated pin/rail state;
- transmit a bounded frame from a caller-owned buffer;
- receive into a fixed-capacity buffer with explicit length and completion status;
- report timeout, framing/timing error, pulse-width error, buffer overrun, reset, and link-unavailable states;
- abort and return to idle on malformed timing or partial frame;
- report half-duplex busy/turnaround status and never deliver the module's transmit echo as received data.

No unbounded allocation, silent truncation, automatic retransmission without a higher-layer policy, or false delivery guarantee is permitted. Frame size and timeout constants must come from Issue #68's protocol decision, not be invented here.

### Error and resynchronization semantics

- **Malformed pulse:** reject pulse outside the configured timing window; abort the current frame and increment a specific error counter.
- **Missing pulse / timeout:** expire the current frame at a protocol-derived deadline; do not pad missing bits with plausible data.
- **Capture overrun:** discard the entire affected frame, expose a buffer-overrun fault and return to idle.
- **Lost or duplicated frame:** physical SIR does not provide end-to-end exactly-once delivery. Higher-layer sequence numbers, integrity checks, authentication and replay policy are owned by Issue #68.
- **Transmit echo:** TFBS4711 RXD mirrors TXD during transmit. Mask receive capture during TX and the verified turn-around interval; do not pass echo into the receive stream.
- **Power/reset:** TXD must default inactive and SD must be driven to a documented safe state during reset/unpowered transitions. A translator must not back-power either device. Confirm TFBS4711 SD timing with the vendor: its electrical-characteristics note states SD becomes active after >0.2 µs, while the mode table describes SD high >1 ms. Do not design a hard timing guarantee from this discrepancy without clarification.
- **Clock loss:** abort TX/RX, report link fault, restore the verified clock before accepting a new frame.

## 7. Electrical and power integration

- TFBS4711 VCC1 and VCC2 must remain within 2.4–5.5 V. Do not power either rail from a 1.8 V MCU rail.
- Evaluate a common 2.4 V or 3.3 V logic rail only if the selected nRF52840 board supports it and the min/max thresholds above retain margin across tolerance and load. Otherwise use a dual-supply level translator with partial-power-down isolation and verified rise/fall time.
- The IRED path has 200–430 mA pulse current limitation (300 mA typical). Size the power path and local decoupling for the pulse, not its 0.6 mA typical average VCC1 dynamic current. The battery/power-budget model belongs to ADR 0022; no runtime estimate is made here.
- Use the recommended local capacitors and review the current-control resistor and layout with the exact power source. Measure rail droop during optical bursts and concurrent sensor/radio startup.
- TXD must never remain high for more than 100 µs; the module's protection disables the LED driver after this condition. Firmware and hardware reset defaults must keep TXD inactive.
- RXD is push-pull; do not add an external pull-up or assume open-drain behavior. The datasheet describes a weak pull-up in shutdown.
- The device's eye-safety classification is not a whole-helmet certification. Any final product assessment must consider the actual operating current, optical geometry, enclosure, use environment and applicable standards.

## 8. Acceptance and verification plan

### Deterministic software tests (before hardware)
- Verify exact 115.2 kbit/s bit-cell and 3/16 pulse schedule, polarity and bit-position using integer/fractional tick arithmetic.
- Test start/data/stop patterns, consecutive zeroes/ones, all-zero/all-one data, and frame boundaries.
- Inject pulse widths below/within/above the TFBS4711 RXD range, leading-edge jitter up to the datasheet bound, bit-period drift, missing/extra edges, and delayed interrupts.
- Prove buffer bounds, capture overrun, timeout, reset and resynchronization behavior.
- Verify transmit echo is discarded and half-duplex transitions do not leak echo into received frames.
- Validate level-state logic for reset, power-off and partial-power combinations.

### Hardware-only verification (Issue #80 / M4-HIL)
- Capture TXD, optical output (with suitable instrumentation), RXD, timer reference and rail voltages simultaneously.
- Measure pulse width, pulse position, jitter, receiver latency, startup/shutdown and bit-period error at 9.6/115.2 kbit/s where supported by the selected controller.
- Exercise consecutive pulse patterns, maximum frame length, worst-case RX pulse density, simultaneous MCU/radio/sensor load and CPU interrupt stress.
- Verify logic levels at both ends across supply tolerance, reset, brownout, shutdown and one-sided power removal.
- Test optical link with controlled distance/alignment/ambient light only after an approved fixture and safe procedure exist; report BER and range only from reproducible data with defined conditions.
- If an external encoder is selected, verify 16XCLK frequency/jitter and receiver pulse-width compatibility against the exact transceiver.
- Record exact MCU/transceiver/controller revisions, firmware SHA, instrument calibration, raw-data hashes, and sanitized results in the evidence manifest.

## 9. Unresolved items

- Final board, nRF52840 silicon revision/build code, VDD and clock source.
- Final transceiver/link component; TFBS4711 remains only a candidate.
- Whether the native adapter meets CPU/interrupt budget under concurrent workloads.
- Exact SIR timing tolerance and acceptable clock error for the selected peer/controller.
- Whether TFBS4711 RXD pulse-width variation is accepted by TIR1000 or MCP2122; current evidence does not establish this.
- Whether a dedicated 1.8432 MHz oscillator is acceptable if an external encoder is used.
- Exact level translator and partial-power-down behavior, if required.
- TFBS4711 SD timing discrepancy and power-on/turn-around behavior; vendor clarification required.
- Frame length, timeout, integrity, authentication, sequence and retry policy from Issue #68.

No optical range, sunlight immunity, bit-error rate, end-to-end latency, power/runtime, reliability, safety or deployment claim is made by this ADR.

## 10. References (accessed 2026-11-30)

1. Vishay, TFBS4711 SIR 115.2 kbit/s Infrared Transceiver Module, document 82633, Rev. 3.9, 2024-04-10. https://www.vishay.com/docs/82633/tfbs4711.pdf
2. Nordic Semiconductor, nRF52840 Product Specification, Rev. 1.11, October 2024, UARTE/TIMER/GPIOTE/PPI/GPIO and revision history. https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/rev_history.html
3. Microchip Technology, MCP2122 Infrared Encoder/Decoder, DS20001894D (2024). https://ww1.microchip.com/downloads/aemDocuments/documents/APID/ProductDocuments/DataSheets/MCP2122-Data-Sheet-DS20001894.pdf
4. Microchip Technology, MCP2122 product status and parametrics, accessed 2026-11-30. https://www.microchip.com/en-us/product/MCP2122
5. Texas Instruments, TIR1000/TIR1000I Standalone IrDA Encoder and Decoder, SLLS228G, December 1995, revised August 2015. https://www.ti.com/lit/ds/symlink/tir1000.pdf
6. Texas Instruments, TIR1000 product status and features, accessed 2026-11-30. https://www.ti.com/product/TIR1000


## 11. Issue #185 acceptance traceability

| Issue #185 acceptance | ADR evidence |
|---|---|
| Revision-pinned transceiver/MCU timing and electrical constraints | Sections 2.1–2.3 and 10 |
| Direct UARTE feasibility decision | Section 3 (rejected) |
| Bounded TX/RX architecture or justified alternative | Sections 4–6 |
| Voltage translation and power sequencing | Sections 2.3 and 7 |
| Error, timeout, malformed-pulse, loss, duplication and resynchronization semantics | Section 6 |
| Executable software tests and hardware-only verification boundary | Section 8 |

This closes the research/documentation decision only. Exact board and transceiver selection (#79), higher-layer protocol (#68), M4 entry, firmware implementation, and hardware conformance remain separate gates. The preferred TIMER/GPIOTE/PPI path is a prototype-evaluation recommendation, not an implemented or validated controller.
