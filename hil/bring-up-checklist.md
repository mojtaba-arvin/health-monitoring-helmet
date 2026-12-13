# Hardware bring-up checklist

**Status: PREPARATION ONLY — NO PHYSICAL HARDWARE RESULT RECORDED**

This is a record template, not authorization to procure, power, mount, calibrate or test hardware. Before any physical activity, identify the exact assembly, verify the reviewed electrical design and procedure, and satisfy any applicable external procurement/payment, safety, legal or site prerequisites. Engineering decisions are recorded in ADRs; a separate owner-attestation step is not required. Record unknowns as UNVERIFIED and stop dependent steps.

Before recording physical identity, use [the M4 physical assembly intake](assemblies/README.md). It distinguishes ADR 0010 candidates from observed installed parts and lists the minimum identity, design, power and lab evidence needed to unblock Issue #80.

## 0. Authorization and identity — mandatory before power-on

- [x] M4 entry gate #78 is accepted (verified live).
- [x] Optional M4 candidate research #79 / ADR 0010 is available as reference only; it is not a prerequisite, selected BOM, or evidence of physical possession or an installed assembly.
- [x] M1 HAL #60 and M2 firmware #70 prerequisites are closed in live GitHub state; software/emulator evidence is not physical HIL evidence.
- [ ] Exact physical board/MCU/sensor/link assembly is identified and matched to a reviewed schematic/BOM before any power-on.
- [ ] Board manufacturer, exact part number, PCB revision and serial/asset identifier recorded.
- [ ] MCU exact part number, silicon revision and package recorded.
- [ ] Each sensor manufacturer, full part number, silicon/package revision and lot/marking recorded.
- [ ] Each link component (transceiver/optical emitter/receiver, connector, cable) exact part number and revision recorded.
- [ ] Approved schematic, BOM, PCB layout, assembly and wiring revisions recorded.
- [ ] Datasheet revision and official URL recorded for every fitted component.
- [ ] Reviewed power, mounting, optical geometry, sample configuration and calibration decisions linked to the exact physical assembly; any applicable external authorization is evidenced separately.
- [ ] Test operator, observer, date/time, environment and equipment identities recorded.
- [ ] No participant or health data is collected under this software bring-up checklist.

## 1. Visual, electrical and power inspection
- [ ] Assembly matches approved BOM, schematic and PCB revision.
- [ ] Polarity, orientation, solder joints, connector pinout and shorts inspected.
- [ ] Supply rails and operating limits taken from approved component datasheets and hardware decision; never guessed.
- [ ] Current-limited first-power procedure and emergency power disconnect documented.
- [ ] Idle/startup current and rail measurements recorded with instrument identity and calibration status.
- [ ] Reset, brownout and power-cycle behavior checked against approved board requirements.
- [ ] No power limit, battery life or thermal conclusion inferred from simulation.

## 2. MCU startup and firmware identity
- [ ] Firmware image SHA, build profile, toolchain and configuration hash recorded.
- [ ] Reset cause and boot diagnostics captured without secrets or health data.
- [ ] Clock and monotonic timer initialization verified against approved MCU configuration.
- [ ] Watchdog initialization and recovery path checked.
- [ ] Required bus/peripheral initialization order recorded from approved firmware.
- [ ] Sensor reset, identity read and self-test results recorded per exact sensor revision.
- [ ] Startup timeout/failure leaves input explicitly unavailable/faulted; no fabricated sample is emitted.
- [ ] Local alert-path checks are performed only under separately approved scope and do not depend on gateway/link availability.

## 3. Sensor communication and typed contract
For each PPG and IMU independently:
- [ ] Bus type, controller, pins, address/chip-select, mode, frequency and electrical levels match approved design and datasheet.
- [ ] Device identity/revision register matches physical marking and approved BOM.
- [ ] Configuration read-back matches approved configuration record.
- [ ] Data-ready/interrupt and FIFO behavior checked without assuming an unapproved sample rate.
- [ ] Bus NACK/timeout, disconnect, malformed transfer, FIFO overrun and device fault injected where supported.
- [ ] Each failure is explicit non-valid status; no stale buffered sample is presented as current.
- [ ] PPG exposes channel/LED-slot identifiers, raw ADC count, configuration identifier, timestamp, sequence and status.
- [ ] IMU exposes three raw acceleration counts, three raw angular-rate counts, configuration identifier, timestamp, sequence and status.
- [ ] No driver emits bpm, SpO2, orientation, impact severity, fall labels, risk scores or alerts.
- [ ] Sample metadata status is preserved; consumers reject every non-valid status.

## 4. Timestamp, sequence and queue behavior
- [ ] Acquisition timestamp source is approved MCU monotonic clock.
- [ ] Timestamp unit/conversion recorded; wall-clock is not substituted.
- [ ] Per-device sequence startup/restart and rollover behavior documented.
- [ ] Timestamp and sequence strictly advance for accepted observations.
- [ ] Duplicate, out-of-order, delayed and stale observations are rejected or explicitly marked.
- [ ] Queue full/overflow behavior is explicit and does not silently overwrite unread data.
- [ ] Fault/recovery clears or invalidates buffered samples according to approved driver contract.
- [ ] No numeric freshness timeout is invented; any threshold requires its own approved decision.

## 5. Driver conformance harness
- [ ] Adapter startup and self-test completed before readiness checks.
- [ ] check_ppg_ready / check_imu_ready pass for each fitted device.
- [ ] check_ppg_stream / check_imu_stream pass with documented finite sample count.
- [ ] Repeated/equal/decreasing timestamps fail.
- [ ] Repeated/decreasing sequence numbers fail.
- [ ] Invalid sample metadata is rejected while retaining exact status.
- [ ] Injected transport/device/FIFO faults return expected unavailable status.
- [ ] Recovery does not replay pre-fault buffered samples as fresh.
- [ ] Raw PPG and IMU fields are preserved exactly through driver boundary.
- [ ] Test output is labelled PHYSICAL-HIL only when run on identified physical assembly; host/simulator results remain SOFTWARE.

## 6. Link, fault and resilience checks
- [ ] Link component identity, wiring, interface and approved configuration verified.
- [ ] Link disconnected, blocked, corrupted, delayed and reconnected cases tested.
- [ ] Local acquisition and local alert behavior remain independent of link availability, within approved firmware scope.
- [ ] Link fault is visible and cannot make an unavailable sensor appear healthy.
- [ ] Brownout, reset, watchdog and reconnect recovery checked without losing fault provenance.
- [ ] EMI, sunlight/ambient-light, range, mechanical impact and battery-duty-cycle tests use separate approved procedures and calibrated equipment; this checklist alone does not establish them.

## 7. Recording and closeout
- [ ] Test session identifier contains no participant identity.
- [ ] Raw recording retention/storage location explicitly authorized; no raw health data uploaded to GitHub.
- [ ] Software, firmware, driver, board, sensor, link and configuration hashes recorded.
- [ ] Procedure/checklist revision and calibration references recorded.
- [ ] Each test is PASS / FAIL / NOT RUN / UNVERIFIED with concise observation.
- [ ] Deviations and faults preserved; failed tests are not silently rerun or overwritten.
- [ ] Physical evidence reviewed against M4 acceptance criteria before any hardware-verification claim.
- [ ] Software, Renode and physical HIL reports stored and cited separately.

## Per-assembly evidence record

| Field | Value |
|---|---|
| Evidence class | SOFTWARE / RENODE / PHYSICAL-HIL |
| Hardware research / Issue #79 / ADR 0010 | ACCEPTED — CANDIDATE RECOMMENDATION ONLY |
| M4 entry / Issue #78 | ACCEPTED |
| Exact physical assembly selection / identity | UNVERIFIED |
| Board manufacturer / exact part / revision | UNVERIFIED |
| MCU exact part / silicon revision | UNVERIFIED |
| PPG exact part / revision / lot | UNVERIFIED |
| IMU exact part / revision / lot | UNVERIFIED |
| Link components / revisions | UNVERIFIED |
| Schematic / BOM / PCB revisions | UNVERIFIED |
| Firmware SHA / driver SHA | UNVERIFIED |
| Configuration hash / calibration reference | UNVERIFIED |
| Test procedure revision | UNVERIFIED |
| Operator / observer / date / environment | UNVERIFIED |
| Instruments / calibration status | UNVERIFIED |
| Test outcomes and deviations | NOT RUN |
| Raw health data collected | NO — unless separately approved |

**Current recorded outcome:** NOT RUN. ADR 0010 is a source-backed candidate recommendation only. No exact physical board, fitted sensor/link component, assembly, calibration or HIL operator/instrument evidence is available in this repository state. Do not mark any physical checklist item PASS until its actual observation and provenance are recorded.


## Physical evidence manifest

Before a physical run, create a record conforming to \`hil/physical-evidence.schema.json\`. The record must identify the exact assembly BOM, board/MCU and fitted PPG/IMU/link parts, firmware source/build/image, measured power rails, calibrated instruments and certificate hashes, procedure revision, environment, test outcomes and sanitized artifacts.

Validate the record with:

\`\`\`sh
python3 tools/validate_hil_evidence.py PATH_TO_MANIFEST.json --require-physical-pass
\`\`\`

A \`planned/not_run\` record is not a test result. An executed failure is valid failure evidence and must be retained, but it does not pass M4. Host/simulator/Renode output cannot be relabeled as PHYSICAL-HIL. No physical manifest is currently present; the physical outcome remains NOT RUN.
