# ADR 0006: Sensor candidates and raw-data contract

- Status: PROPOSED — AGENT-OWNED DESIGN-STAGE DECISION
- Date: 2026-11-25
- Decision authority: delegated engineering decision for reversible candidate selection; final physical configuration remains owner-gated
- Scope: candidate PPG optical front-end and six-axis IMU only
- Decision task: M1-SENSOR (#55)

## Context and constraints

The current engineering requirements call for raw PPG/SpO2-related optical data and inertial data for fall/motion research. They do not approve a sensor placement, board, MCU, optical stack, sample rate, calibration procedure, or procurement. The helmet's final optical contact location is still unresolved. A datasheet feature is not proof of signal quality on a helmet or of physiological accuracy.

This ADR records an agent-owned, source-backed candidate recommendation for the next engineering design stage. No separate owner approval or peer review is required for this reversible comparison. It does not authorize hardware purchase, fabrication, placement, participant testing, or product claims.

## PPG optical front-end options

| Part | Exact source revision | Datasheet-grounded characteristics | Trade-off |
|---|---|---|---|
| MAX86141 | ADI MAX86140/MAX86141 Data Sheet Rev. 5, 2023-08-24 | Two simultaneous optical readout channels; 19-bit charge-integrating ADC; three programmable LED current drivers; up to six LEDs with external mux; SPI; 1.8 V main rail and 3.1–5.5 V LED rail; 128-word FIFO | Flexible external LED/photodiode geometry for a custom helmet mount; requires optical component selection and mechanical/ambient-light work |
| MAX30102 | ADI Data Sheet 19-7740, Rev. 1, 10/18 | Integrated red/IR LEDs, photodetector, optical elements and cover glass; 18-bit ADC; I2C; 1.8 V core and separate 3.1–5.0 V LED supply; 5.6 × 3.3 × 1.55 mm module | Simpler integrated optical package; less freedom to tailor LED/photodiode geometry to the final helmet contact site |

### PPG recommendation

Prefer **MAX86141** as the candidate for the next design stage because its two optical channels and external LED/photodiode arrangement allow the optical geometry to be designed around a yet-to-be-approved helmet contact location. Keep MAX30102 as the lower-complexity fallback if the final mechanical site is compatible with its integrated optical package.

This is not a claim that MAX86141 will work at the forehead, temple, or any other helmet location. Optical placement, contact pressure, ambient-light shielding, motion artefact, skin-tone performance, and signal quality require a separately approved physical evaluation.

## IMU options

| Part | Exact source revision | Accelerometer / gyroscope range | Current and buffering | Trade-off |
|---|---|---|---|---|
| ICM-42686-P | TDK InvenSense DS-000348 Rev. 1.4, 2024-11-19 | ±32 g / ±4000 dps | 0.70 mA low-noise six-axis mode; 2 KB FIFO; 24 MHz SPI, 1 MHz I2C, 12.5 MHz I3C | Highest acceleration and angular-rate range among the compared candidates; recommended for impact headroom, but still requires saturation and mounting validation |
| BMI270 | Bosch BST-BMI270-DS000-08, document revision 1.6, March 2026 | ±16 g / ±2000 dps | 685 µA typical at full ODR; 2 KB FIFO; I2C and SPI | Lowest-risk low-power wearable option, but half the accelerometer range of ICM-42686-P |
| LSM6DSOX | ST DS12814 Rev. 4, June 2024 | ±16 g / ±2000 dps | 0.55 mA in combo high-performance mode; FIFO up to 9 KB; SPI, I2C and I3C; embedded machine-learning core and finite-state machine | Strong low-power and on-sensor feature set, but does not provide the ±32 g range of ICM-42686-P |

### IMU recommendation

Prefer **ICM-42686-P** for the next design stage because its ±32 g accelerometer and ±4000 dps gyroscope ranges provide more headroom for impact-oriented research than the ±16 g / ±2000 dps alternatives. Its typical low-noise six-axis current is 0.70 mA. This is a component-level comparison only; no claim is made that ±32 g is sufficient for every helmet impact or that the sensor will not saturate in the final mounting.

BMI270 is the power-oriented fallback. LSM6DSOX is the larger-FIFO/embedded-feature fallback. Neither should be treated as interchangeable without revalidating the algorithm and signal contract.

## Proposed raw sensor contract

The sensor HAL must expose raw, timestamped observations and explicit quality/fault metadata. It must not emit derived heart rate, SpO2, fall classifications, risk scores, or alerts.

### PPG sample

- Monotonic acquisition timestamp and per-device sequence number.
- Optical channel identifier and LED slot/configuration identifier.
- Raw ADC count, configured integration/gain metadata, and saturation/overflow flags.
- Validity/quality state and explicit bus/FIFO/device faults.
- No implicit conversion to bpm or SpO2 in the driver.

### IMU sample

- Monotonic acquisition timestamp and per-device sequence number.
- Raw three-axis acceleration and angular-rate samples, plus the active full-scale configuration.
- FIFO overrun, stale-sample, saturation, self-test, and bus-fault status.
- Conversion metadata sufficient to reconstruct SI units without losing raw counts.
- No fall label, impact severity, or alert decision in the driver.

### Common contract rules

- Sensor timestamps use the MCU monotonic clock; wall-clock time is added only by a higher layer.
- Missing, stale, saturated, or invalid samples are explicit; they are never silently replaced with plausible values.
- Sensor drivers own bus protocol, register configuration, data-ready handling, FIFO draining, and device self-test reporting.
- Algorithm code owns filtering, physiological estimation, event detection, and quality interpretation.
- Sample rates, LED currents, optical gain, filter cut-offs, and calibration constants remain UNSET until the approved placement and algorithm requirements define them.
- Sensor location, board, MCU, wiring, power budget, procurement, and physical verification remain separate decisions.

## Agent-owned design-stage recommendation

Recommend MAX86141 and ICM-42686-P as the preferred component candidates for the next engineering stage, with MAX30102 and BMI270/LSM6DSOX retained as documented alternatives. Approval does not select a physical location, board, optical geometry, sample rate, calibration, or procurement.

## Not approved by this ADR

- Any sensor placement on the helmet or on a person's body.
- Optical/mechanical design, contact force, enclosure, shielding, or thermal design.
- Board, MCU, bus wiring, power architecture, or component purchase.
- Sample-rate, LED-current, gain, filter, or calibration values.
- Physical tests, human-subject testing, clinical accuracy, safety certification, or product claims.

## Sources

- MAX86141 product page and Rev. 5 datasheet: https://www.analog.com/media/en/technical-documentation/data-sheets/max86140-max86141.pdf
- MAX30102 Data Sheet 19-7740 Rev. 1: https://www.analog.com/media/en/technical-documentation/data-sheets/max30102.pdf
- ICM-42686-P Data Sheet DS-000348 Rev. 1.4: https://invensense.tdk.com/wp-content/uploads/documentation/ds-000348__icm-42686-p-datasheet.pdf
- BMI270 Data Sheet BST-BMI270-DS000-08 Rev. 1.6: https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmi270-ds000.PDF
- LSM6DSOX Data Sheet DS12814 Rev. 4: https://www.st.com/resource/en/datasheet/dm00557899.pdf
