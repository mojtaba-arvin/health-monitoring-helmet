# Physical assembly intake for M4 HIL

**Status: INTAKE TEMPLATE ONLY — no physical assembly is selected or evidenced.**

This directory is the source of truth for revision-pinned, physically inspected HIL assemblies. A candidate in ADR 0010 is not an installed part. Do not copy candidate values into an executed evidence manifest unless they were read from the actual assembly and matched to its reviewed design.

## Gate before any physical activity

1. Confirm the hardware is physically available and identify its custodian/location.
2. Record the exact board, MCU, fitted components, wiring, power domains and assembly revisions below.
3. Match the observed assembly to an approved schematic, BOM and PCB/assembly revision.
4. Review the power/logic-level design, reset and partial-power behavior, current-limited first-power method, disconnect method and test procedure.
5. Confirm applicable site, safety, legal and procurement prerequisites separately.
6. Only then schedule inspection/bring-up. Unknown or mismatched items remain UNVERIFIED and dependent steps stop.

This intake does not authorize procurement, soldering, mounting, battery connection, power-on, calibration or testing.

## Candidate reference (not a physical selection)

ADR 0010 currently recommends the following laboratory candidates only:

| Subsystem | Candidate | Physical status |
|---|---|---|
| Development board | Nordic nRF52840 DK, PCA10056 | UNVERIFIED |
| MCU | nRF52840 (exact silicon revision/build code must be read from device) | UNVERIFIED |
| PPG | Analog Devices MAX86141ENP+ | UNVERIFIED |
| IMU | TDK InvenSense ICM-42686-P | UNVERIFIED |
| Optical link | Vishay TFBS4711, conditional on the separate controller/electrical design | UNVERIFIED |
| Power and interconnect | No battery, charger, regulator, translator, connector or harness selected | UNVERIFIED |

The nRF52840 DK is a laboratory development platform, not a helmet-ready or production board. MAX86141 requires reviewed 1.8 V core and 3.1–5.5 V LED supply domains and level-translation analysis. TFBS4711 must not be wired as a UART byte-level device; its controller, pulse timing, logic margin and partial-power isolation remain unresolved. See ADR 0010 and ADR 0011.

## Assembly intake — fill from physical markings and controlled design records

Copy this section into a new assembly record only after inspecting a real assembly. Use NOT INSTALLED or UNVERIFIED rather than guessing.

| Field | Observed value / evidence reference |
|---|---|
| Assembly ID | UNVERIFIED |
| Physical availability and location | UNVERIFIED |
| Custodian / access arrangement | UNVERIFIED |
| Board manufacturer and exact model | UNVERIFIED |
| Board part/assembly number | UNVERIFIED |
| PCB revision | UNVERIFIED |
| Board serial / asset ID | UNVERIFIED |
| MCU full part number and package | UNVERIFIED |
| MCU silicon revision / build code | UNVERIFIED |
| PPG manufacturer / full part number / package | UNVERIFIED |
| PPG silicon revision / lot / marking | UNVERIFIED |
| IMU manufacturer / full part number / package | UNVERIFIED |
| IMU silicon revision / lot / marking | UNVERIFIED |
| Optical transceiver / emitter / receiver part and revision | UNVERIFIED |
| SIR controller / encoder / decoder part and revision | UNVERIFIED |
| Level translator / buffer part and revision | UNVERIFIED |
| Regulators / power-path / protection part numbers | UNVERIFIED |
| Connector, cable and harness part numbers | UNVERIFIED |
| Schematic revision and controlled path | UNVERIFIED |
| BOM revision and controlled path | UNVERIFIED |
| PCB layout / assembly drawing revision | UNVERIFIED |
| Wiring / pin-map revision | UNVERIFIED |
| Power source type and exact model | UNVERIFIED |
| Intended rail names and nominal values from approved design | UNVERIFIED |
| Reset, enable and partial-power isolation design | UNVERIFIED |
| Datasheet revision/source for every fitted component | UNVERIFIED |
| Known substitutions / rework / deviations | UNVERIFIED |

## Electrical design review — required before connection

- [ ] Every fitted part matches the controlled BOM and schematic, including package, revision and lot where applicable.
- [ ] Every supply rail has a documented source, tolerance, sequencing, current limit and load envelope.
- [ ] PPG core and LED rails are independently identified; the MAX86141 SPI/control voltage domains and translator direction/enable are reviewed.
- [ ] IMU VDD/VDDIO domains and bus pins are reviewed against the exact fitted revision.
- [ ] Optical transceiver TXD/RXD thresholds, controller waveform, timing, reset defaults and partial-power behavior are reviewed.
- [ ] No device can be back-powered through an unpowered I/O domain.
- [ ] Pin conflicts, solder bridges, pull-ups, termination and debug/UART routing are checked against the exact board revision.
- [ ] First-power procedure uses a reviewed current-limited source and an accessible emergency disconnect.
- [ ] Any unresolved electrical incompatibility blocks power-on.

## Instrument and lab readiness

| Role | Instrument model / serial | Calibration certificate / due date | Status |
|---|---|---|---|
| Voltage / rail measurement | UNVERIFIED | UNVERIFIED | NOT READY |
| Current / power measurement | UNVERIFIED | UNVERIFIED | NOT READY |
| Oscilloscope / timing | UNVERIFIED | UNVERIFIED | NOT READY |
| Logic analyzer / bus capture | UNVERIFIED | UNVERIFIED | NOT READY |
| Programmable supply / fault injection | UNVERIFIED | UNVERIFIED | NOT READY |
| Temperature / environment measurement | UNVERIFIED | UNVERIFIED | NOT READY |

Record lab/site identifier, ambient temperature, humidity, operator role, observer role, procedure revision and calibration certificate hashes in the physical evidence manifest. Expired or missing calibration blocks the affected measurement.

## Minimum response needed to unblock Issue #80

A concise reply with the following is enough to start the identity review:

1. Hardware available: yes/no; exact board model and PCB revision.
2. Board identity: serial/asset ID and MCU marking/revision (or explicitly unavailable).
3. Fitted sensors: exact PPG and IMU part numbers; say not installed if absent.
4. Optical link: exact transceiver and controller part numbers; say not installed if absent.
5. Design records: schematic/BOM/PCB revision and wiring/pin map, or state that these do not exist.
6. Power: actual supply/regulator/translator models and documented rail design.
7. Lab: available calibrated instruments and calibration validity; otherwise not available.

Do not purchase parts or energize an unknown assembly to fill this intake. If the only available item is an unmodified nRF52840 DK, report that explicitly; it can support a separate board-only inventory/design review, but it does not satisfy the full physical HIL acceptance in Issue #80.

Intake records may contain non-sensitive hardware asset identifiers and design references only. Do not attach raw sensor output, participant/health data, credentials, or unredacted photos/logs; sanitized evidence handling is governed by the physical manifest contract.

## Transition to accepted HIL evidence

After identity and design review, create a versioned assembly BOM under hil/assemblies/, record its SHA-256 in the executed manifest, and follow hil/bring-up-checklist.md. A physical run must use hil/physical-evidence.schema.json and pass:

```sh
python3 tools/validate_hil_evidence.py PATH_TO_MANIFEST.json --require-physical-pass
```

Planned/not-run records are preparation only. Failed or interrupted physical runs must be preserved. Never commit raw health recordings, participant identifiers, credentials, or unredacted instrument exports.
