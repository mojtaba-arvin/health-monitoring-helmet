# STM32H7 / ICM-42686 Reference Candidate

<badge>Candidate only</badge>

This is a source-backed, reproducible **pinout and component candidate** for an external STM32H753ZIT6 host and a TDK InvenSense ICM-42686-P six-axis IMU.

## Status

- Design stage: **CANDIDATE**
- Schematic: **PINOUT ONLY — intentionally unconnected**
- PCB: **UNROUTED**
- Physical verification: **NOT PERFORMED**
- Manufacturing release: **NO**
- All unverified physical details are explicitly marked **UNVERIFIED**.

The STM32H753ZIT6 is an external host MCU, not fitted to this sensor carrier. The carrier contains the IMU, three decoupling capacitors, and a 2x5 host connector.

## Source-backed operating constraints

- ICM-42686-P VDD: **1.71–3.6 V**; candidate target: **3.3 V host target**.
- ICM-42686-P VDDIO: **1.71–3.6 V**; candidate target: **3.3 V host target**.
- STM32_VDD: **1.62–3.6 V** for the external STM32H753ZIT6; candidate target: **3.3 V host target**.
- SPI: 4-wire, active-low chip select, maximum SCLK **24 MHz** per DS-000348 v1.4.
- Package: 14-pin LGA, **2.5 x 3.0 x 0.91 mm**.
- Pin 9 is used as INT2 in this candidate; if configured as FSYNC and FSYNC is unused, the datasheet requires it to be connected to GND.

## Decoupling BOM

The TDK typical SPI circuit specifies:
- C1: 0.1 uF X7R ±10% from VDD to GND.
- C2: 2.2 uF X7R ±10% from VDD to GND.
- C3: 10 nF X7R ±10% from VDDIO to GND.

The selected TDK order codes are listed in BOM.bom and SOURCES.md. Effective capacitance under DC bias, temperature, tolerance, and aging has not been analyzed; verify before fabrication.

## Pin and reserved-pin constraints

- Pins 2, 3, and 10: no-connect or GND, per datasheet.
- Pins 7 and 11: connect to GND, per datasheet.
- Pin 9: INT2 in this candidate; connect to GND if configured as FSYNC and FSYNC is unused.
- Pin 6: GND.
- VDD is pin 8; VDDIO is pin 5.

See [INTERFACE.md](INTERFACE.md) for the complete package pin map and J1 host connector mapping.

## Provisional footprint and DRC

The ICM-42686-P footprint uses a **provisional 4-3-4-3 perimeter pad-number mapping** based on the datasheet pin-location diagram. The 0.25 mm square pads and their geometry are placeholders, not a manufacturer-recommended land pattern. The default 0.20 mm netclass clearance only checks this provisional candidate geometry. This footprint is **UNVERIFIED** and must not be used for fabrication until package orientation, land pattern, solder-mask strategy, and fabricator capability are independently confirmed.

## Deterministic behavioral contract

The deterministic tests validate only source-backed voltage windows, the 4-wire SPI clock/pin contract, decoupling values, and reserved-pin constraints. They are **not SPICE simulation**, do not model current draw or motion accuracy, and provide no measured, HIL, physical, or clinical evidence.

## Reproducible validation

The repository KiCad 9 workflow opens the project, runs ERC and DRC, checks schematic/PCB parity, exports the BOM, and uploads validation evidence. Passing CI does not mean the design is manufactured or physically validated.

**NOT FOR FABRICATION — NOT MANUFACTURED — NOT PHYSICALLY VERIFIED — UNVERIFIED.**
