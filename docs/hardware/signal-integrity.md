# I2C/SPI signal-integrity design notes

**Status:** source-backed design-review guidance only  
**Profiles:** `helmet-nrf52840-max86141`, `helmet-stm32h7-icm42686`  
**Physical status:** both reference schematics are pinout-only/unconnected and both PCBs are unrouted. No electrical net, trace, stackup, impedance, bus load, oscilloscope, EMC, or physical validation result is established by this document.

This document records component timing limits and manufacturer layout instructions without turning them into claims about an unbuilt board. `UNSET` means the design has not specified a value; `UNVERIFIED` means a proposal exists but has not been independently checked. A datasheet timing-table load condition is not the measured load of either candidate.

## 1. Profile and bus inventory

| Reference profile | Host and logic target | Sensor and source revision | Candidate bus | I2C disposition |
|---|---|---|---|---|
| [nRF52840 / MAX86141](reference-designs/helmet-nrf52840-max86141/README.md) | u-blox NINA-B306-01B-00; 1.8 V host-side logic target, source UBX-17052099 R15 (2026-02-16) | Analog Devices MAX86141ENP+; MAX86140/MAX86141 Data Sheet Rev. 5 (document 19-100051; PDF footer 7/23) | Four-wire SPI: SCLK, SDI, SDO, active-low CSB | MAX86141 has no I2C interface. Do not assign I2C to this profile. |
| [STM32H7 / ICM-42686-P](reference-designs/helmet-stm32h7-icm42686/README.md) | STM32H753ZIT6; 3.3 V host target, source DS12117 Rev. 10 | TDK InvenSense ICM-42686-P; DS-000348 Rev. 1.4 (2024-11-19) | Four-wire SPI: SCLK, SDI, SDO, active-low CS | The component also supports I2C, but this candidate maps SPI and does not route I2C. I2C values below are an alternative-interface reference only. |

The MAX86141 data sheet describes SPI/QSPI/Micro-wire/DSP-compatible host interfaces; it does not specify I2C. The ICM-42686-P data sheet supports I3C, I2C, and SPI. Its I2C typical circuit uses open-drain SDA/SCL and requires pull-up resistors (10 kΩ is shown as an example); for I2C mode, AP_CS is tied to VDDIO. The current STM32 candidate instead maps AP_CS as active-low SPI chip select. Do not change bus mode without revising the pin map, schematic, firmware contract, and evidence baseline.

## 2. Source-backed timing limits

### 2.1 MAX86141 — four-wire SPI

Source: Analog Devices, *MAX86140/MAX86141 Data Sheet*, document 19-100051, Rev. 5 (PDF footer 7/23):
- Electrical Characteristics, Table on PDF page 8.
- Detailed SPI Timing, PDF page 53.
- Layout Guidelines, PDF page 49.
- Typical Application Circuits, PDF page 88.

| Parameter | Datasheet value | Interpretation for this candidate |
|---|---:|---|
| SCLK frequency | 4 MHz maximum | Do not configure this sensor above 4 MHz. |
| SCLK/SDI/CSB input thresholds | VIL 0.4 V maximum; VIH 1.4 V minimum | Datasheet digital-I/O limits under the stated 1.8 V supply conditions; nominal host voltage match is not measured margin. |
| SCLK period | 125 ns minimum | Datasheet timing limit. |
| SCLK high / low pulse width | 40 ns minimum each | Datasheet timing limit. |
| CSB fall to first SCLK rising edge (`tCSS0`) | 20 ns minimum | CSB setup requirement. |
| CSB fall to SCLK rise (`tCSH0`) | 5 ns minimum | Applies to the inactive rising edge preceding the first rising edge. |
| CSB rise to SCLK rise (`tCSH1`) | 500 ns minimum | Applies to the 24th rising edge; preserve the specified transaction boundary. |
| SCLK rise to CSB fall (`tCSF`) | 500 ns minimum | Applies to the 24th rising edge. |
| CSB high pulse width (`tCSPW`) | 250 ns minimum | Minimum high interval between framed transactions. |
| SDI setup / hold (`tDS`, `tDH`) | 10 ns minimum each | Input timing requirement. |
| SCLK fall to SDO transition (`tDOT`) | 35 ns maximum at `CLOAD = 50 pF` | 50 pF is the datasheet test condition, not this board's load. |
| CSB fall to SDO enabled (`tDOE`) | 12 ns minimum at `CLOAD = 0 pF` | Datasheet test condition only. |
| CSB rise to SDO high-impedance (`tDOZ`) | 25 ns maximum | Output-disable timing. |
| SDI/SCLK/CSB/GPIO1/GPIO2 input capacitance | 10 pF typical | Device-pin value only; total bus capacitance remains UNSET. |

The data sheet marks the SPI timing table as guaranteed by design, not production tested. It does not specify a board-level maximum trace length, controlled impedance, total SPI bus capacitance, or SCLK rise/fall-time limit for this candidate. Those values remain UNSET.

**Pull-ups:** the typical application circuits show system-dependent pull-ups on INT and, depending on GPIO mode, GPIO1/GPIO2; the data sheet explicitly says resistor values must be based on the system design. This candidate maps INT/GPIO signals but selects no resistor or GPIO output mode. Record each applicable pull-up as UNSET until host input mode, reset state, rail, leakage, and measured load are designed. The source does not specify SPI-line pull-up values; do not invent them.

### 2.2 ICM-42686-P — four-wire SPI

Source: TDK InvenSense, *ICM-42686-P Datasheet*, DS-000348 Rev. 1.4:
- I2C timing, Table 5, PDF page 15.
- Four-wire SPI timing, Table 6, PDF page 16.
- Pin descriptions and typical interface circuits, PDF pages 20–21.
- Interface register settings, PDF page 58.

| Parameter | Datasheet value | Interpretation for this candidate |
|---|---:|---|
| SCLK frequency | 24 MHz maximum | Four-wire SPI limit; not a measured operating point. |
| SCLK low / high period | 17 ns minimum each | Datasheet timing limit. |
| CS setup (`tSU,CS`) | 39 ns minimum | Active-low chip-select setup. |
| CS hold (`tHD,CS`) | 18 ns minimum | Chip-select hold. |
| SDI setup / hold | 13 ns / 8 ns minimum | Input timing requirement. |
| SDO valid (`tVD,SDO`) | 21.5 ns maximum at `CLOAD = 20 pF` | 20 pF is the datasheet test condition, not this board's load. |
| SDO hold (`tHD,SDO`) | 3.5 ns minimum at `CLOAD = 20 pF` | Datasheet test condition only. |
| SDO output disable | 28 ns maximum | Output-disable timing. |
| SCLK rise / fall | 2 ns maximum each | Datasheet Table 6 value; not a measured edge on this candidate. |

Table 6's typical operating-circuit header states VDD = VDDIO = 1.8 V and TA = 25°C unless otherwise noted; its note says the timing values are based on characterization of five parts over temperature and voltage. This candidate's interface map uses a 3.3 V host target. Do not treat the pinout-only candidate as proof of timing margin at the host, connector, or routed-board level.

The datasheet gives `DRIVE_CONFIG` reset value `0x05`; its interface-setting table lists `SPI_SLEW_RATE = 5` for SPI. The register controls the sensor's output pins (including SDO/interrupt outputs), not the host's SCLK driver; setting `101` corresponds to the `< 2 ns` output-slew range. The datasheet's ground-bounce warning appears in its I3C-mode note, so it is a reason to review output-edge/return-path behavior, not evidence of an SPI failure. The host-generated SCLK edge must independently satisfy Table 6. No register setting or physical edge has been verified on this candidate.

### 2.3 ICM-42686-P — I2C alternative, not routed

The same DS-000348 Rev. 1.4 data sheet specifies Fast-mode Plus I2C up to 1 MHz. Table 5 gives:
- SCL low period: 0.5 µs minimum; high period: 0.26 µs minimum.
- SDA/SCL rise and fall: 120 ns maximum for the stated 10 pF to 400 pF bus-capacitance condition.
- Bus capacitance `Cb < 400 pF`.
- Repeated START hold/setup: 0.26 µs minimum; data setup: 50 ns minimum; STOP setup and bus-free time: 0.5 µs minimum.
- The typical I2C application circuit states that SDA/SCL are open drain and require pull-ups; 10 kΩ is an example, not a selected value for this design.

These are component-interface limits, not measurements or a selection for the current candidate. Table 5's typical operating-circuit header uses VDD = VDDIO = 1.8 V at 25°C unless otherwise noted; this STM32 candidate targets 3.3 V, so do not claim the alternative I2C timing margin at 3.3 V without a reviewed source condition and measurement. The actual I2C bus capacitance, pull-up resistance, sink-current margin, trace geometry, and rise/fall waveforms are all UNSET. The current STM32 profile is SPI; no I2C pull-ups are specified or fitted.

## 3. Routing, loading, and grounding disposition

| Item | MAX86141 profile | ICM-42686-P profile |
|---|---|---|
| Schematic / PCB state | PINOUT_ONLY_NOT_CONNECTED / UNROUTED | PINOUT_ONLY_NOT_CONNECTED / UNROUTED |
| Actual bus trace length | UNSET | UNSET |
| PCB stackup and dielectric data | UNSET | UNSET |
| Controlled trace impedance | UNSET; no controlled-impedance requirement is declared | UNSET; no controlled-impedance requirement is declared |
| Total bus capacitance | UNSET; 10 pF is the sensor input-capacitance typical value only | UNSET for SPI; the 20 pF SDO timing condition is not board load. I2C `Cb < 400 pF` is an alternative-interface datasheet limit only. |
| Measured signal rise/fall and ringing | UNSET; no SPI SCLK rise/fall limit is specified in the cited MAX86141 table | UNSET; 2 ns is the datasheet SCLK edge value, not a board measurement. I2C alternative limit is 120 ns under Table 5 conditions. |
| SPI pull-ups | No value specified; UNSET | No value specified; UNSET |
| I2C pull-ups | Not supported by MAX86141 | Required only if I2C is selected; current SPI candidate has none. Value UNSET. |
| Host drive strength / output mode | UNSET | UNSET; the SPI slew-rate register setting is not selected by this pinout-only board. |

### 3.1 MAX86141 grounding and optical return

The MAX86140/MAX86141 Rev. 5 Layout Guidelines recommend shorting VDD_ANA and VDD_DIG on the PCB; shorting GND_ANA, GND_DIG, and PGND to one PCB ground plane at the edge of the WLP grid; and placing the ground connection/via close to the AFE. The same section recommends shielding PD_IN with PD_GND to reduce parasitic capacitive coupling. Apply these as layout requirements when the candidate is actually routed. The specified arrangement is a single PCB ground plane. The PD_IN node must be fully shielded by the PD_GND node, as required by the cited layout guidance. The current schematic has no connected nets, so no ground-plane topology or shielding implementation is claimed.

The separate names PGND, GND_ANA, GND_DIG, and PD_GND in the interface map are pin/signal names, not evidence that separate isolated planes have been designed. The data sheet also says to connect PD_GND to PCB GND at one point. Follow the cited manufacturer layout guidance rather than inventing a star point, split-plane geometry, or via count.

### 3.2 ICM-42686-P grounding and reserved pins

DS-000348 Rev. 1.4 identifies pin 6 as GND and requires reserved pins 7 and 11 to connect to GND; pins 2, 3, and 10 may be NC or GND. Pin 9 is used as INT2 in this candidate, so the datasheet's conditional GND instruction for an unused FSYNC input does not apply. The candidate has two host-connector ground pins and the sensor GND pin, but the PCB is unrouted: return-path geometry, plane continuity, via placement, and ground impedance remain UNSET.

Do not infer a maximum trace length, impedance target, pull-up value, or bus-capacitance budget from the connector pitch, package pitch, or a typical datasheet timing load. Select these only after the actual stackup, host drive settings, component loading, and routing are controlled.

## 4. Design-review checklist before any physical claim

- [ ] Freeze the exact profile revision and digest; review the linked schematic, PCB, interface map, component manifest, and BOM.
- [ ] Confirm the selected host voltage domain and sensor VDD/VDDIO range at the actual pins; verify host input thresholds and output drive settings.
- [ ] Confirm the bus mode. MAX86141 is SPI-only; ICM-42686-P is SPI in the current candidate. Any ICM I2C alternative requires a revised pin map, AP_CS-to-VDDIO connection, open-drain pull-ups, and new firmware/evidence.
- [ ] Set the SPI clock at or below the device limit and calculate setup/hold/output-valid margin using the exact host timing and actual loading.
- [ ] Determine actual trace length, stackup, impedance (if controlled), via transitions, total load, and coupling from the routed PCB. Until then each value remains UNSET.
- [ ] Select any INT/I2C pull-up only from the actual output mode, rail, sink-current limits, leakage, bus capacitance, and reset behavior. Do not copy the MAX86141 INT placeholder or ICM 10 kΩ I2C example as a selected resistor.
- [ ] Implement the MAX86141 common-ground and PD_GND shielding guidance; implement ICM-42686-P GND/reserved-pin constraints.
- [ ] Verify local decoupling and power-return paths against each exact component datasheet and BOM.
- [ ] Run ERC/DRC and BOM/source consistency checks on the final routed profile.
- [ ] Measure SCLK, CS, data, INT, overshoot/ringing, rise/fall, and idle levels at the sensor pins with the final host, cable/connector, and load. Preserve scope setup, probe loading, board revision, and raw evidence.
- [ ] Record deviations and evidence against the exact profile digest. No result from a pinout-only candidate transfers to a later routed revision without dependency review.

## 5. Source and board records

### MAX86141 profile
- [Manufacturer source register](reference-designs/helmet-nrf52840-max86141/SOURCES.md)
- [Interface and pin map](reference-designs/helmet-nrf52840-max86141/INTERFACE.md)
- [Component manifest](reference-designs/helmet-nrf52840-max86141/component-manifest.json)
- [BOM file](reference-designs/helmet-nrf52840-max86141/BOM.bom)
- [KiCad schematic](reference-designs/helmet-nrf52840-max86141/nrf52840_max86141.kicad_sch)
- [KiCad PCB](reference-designs/helmet-nrf52840-max86141/nrf52840_max86141.kicad_pcb)

### ICM-42686-P profile
- [Manufacturer source register](reference-designs/helmet-stm32h7-icm42686/SOURCES.md)
- [Interface and pin map](reference-designs/helmet-stm32h7-icm42686/INTERFACE.md)
- [Component manifest](reference-designs/helmet-stm32h7-icm42686/component-manifest.json)
- [BOM file](reference-designs/helmet-stm32h7-icm42686/BOM.bom)
- [KiCad schematic](reference-designs/helmet-stm32h7-icm42686/stm32h7_icm42686.kicad_sch)
- [KiCad PCB](reference-designs/helmet-stm32h7-icm42686/stm32h7_icm42686.kicad_pcb)

## 6. Mandatory non-claims

This guide is a source-backed design review, not a completed SI/PI analysis. Both reference designs remain candidate, pinout-only, unconnected, and unrouted. No trace geometry, controlled impedance, bus load, pull-up selection, measured rise/fall, EMC/EMI result, signal-integrity pass, fabrication release, HIL result, physical safety result, or clinical validity is claimed. There is no physical validation result, no EMC/EMI result, no signal-integrity pass, no fabrication release, and no HIL result.
