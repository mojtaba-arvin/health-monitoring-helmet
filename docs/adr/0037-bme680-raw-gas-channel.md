# ADR 0037: BME680 low-gas raw-register driver contract

- **Status:** Accepted for the software-only driver contract
- **Date:** 2026-12-29
- **Issue:** #982
- **Builds on:** ADR 0006, ADR 0020, ADR 0029, ADR 0030
- **Scope:** One source-pinned BME680 low-gas driver and its raw environmental HAL/simulator contract. This ADR does not select a physical board, module population, gas interpretation, or safety function.

## 1. Decision question and scope boundary

How should the repository add BME680 support without conflating it with BME280, importing an unreviewed vendor runtime, inventing a board-level selection, or turning a raw gas ADC value into an unsupported air-quality or safety claim?

This is a software architecture decision only. The project is authorized to implement the host-testable driver and deterministic simulator fixture. Physical procurement, board population, target activation, calibration, HIL, and any human/environmental exposure claim remain outside this decision.

## 2. Requirements and hazards affected

- **SYS-02** applies: sensor unavailability and invalid acquisition must remain explicit faults and must never be represented as a healthy sample. The BME680 driver uses the common HAL fault contract.
- The applicable architecture boundary is **ENGINEERING.md §5**: exact sensor identity, typed raw values, explicit quality/fault state, source provenance, and a distinct physical-verification boundary.
- This slice does **not** implement FR-01 through FR-05, physiological estimation, alert thresholds, worker exposure limits, or an environmental alarm. It does not claim FR-09 alertable-state behavior for BME680; this driver is not connected to the alert FSM.
- No existing HAZ-01 through HAZ-11 entry directly describes a raw environmental gas channel. This ADR therefore does not relabel an unrelated PPG/IMU/link hazard or claim a hazard has been retired. The misuse risk—treating raw gas ADC values as exposure, IAQ, VOC, or a safety signal—is controlled here by the typed raw-only API, separate gas-valid/heater-stable flags, explicit non-goals, and prohibition on derived claims.
- Any future environmental alarm, exposure interpretation, or safety decision must be a separate task that adds requirement and hazard IDs, a reviewed threshold/measurement rationale, physical calibration, and the applicable external evidence before implementation.

## 3. Source register and evidence quality

Sources reviewed on **2026-12-29**. Each source is used only for the claims listed; normative device behavior comes from the pinned manufacturer datasheet. The reference API is comparison evidence, not the normative authority.

| Publisher and source | Exact revision, URL, and supported claim | Limitation / use |
|---|---|---|
| Bosch Sensortec, **BME680 Datasheet**, document **BST-BME680-DS001-09**, Rev. **1.9**, February 2024. [Official PDF](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme680-ds001.pdf) | Device identity, register map, raw FIELD0 fields, calibration blocks, supported interfaces, and component electrical limits. The document lists technical reference codes 0 273 141 229 and 0 273 141 312. | Primary normative device source. The two codes are software-documentation references only; no board BOM or procurement choice is made here. |
| Bosch Sensortec, **BME68x SensorAPI**, v4.4.8, immutable commit [80ea120a8b8ac987d7d79eb68a9ed796736be845](https://github.com/boschsensortec/BME68x_SensorAPI/tree/80ea120a8b8ac987d7d79eb68a9ed796736be845), **BSD-3-Clause**. | Comparison for variant identification, calibration-block interpretation, FIELD0 decoding, gas range, and gas/heater status bits. | Pinned comparison source only. The project Rust driver is independently implemented; no Bosch source is copied or linked. Preserve the license reference in the source manifest. |
| Bosch Sensortec, **BME680 Application Note**, document **BST-BME680-AN014-06**, Rev. **1.6**, September 2020. [Official PDF](https://www.bosch-sensortec.com/media/boschsensortec/downloads/application_notes_1/bst-bme680-an014.pdf) | Describes a production-oriented post-soldering self-test flow, including reset, identity/trimming checks, and plausibility checks. | A physical post-soldering self-test is a separate board/manufacturing activity; a host fixture cannot satisfy it. |
| Project ADRs 0006, 0020, 0029, and 0030; [BME680 contract](../../contracts/sensors/bme680.md); [raw sample contract](../../contracts/sensors/raw-sample-contract.md). | Project-owned sensor roles, raw/fault semantics, hardware evidence boundaries, and the profile/device/driver/BSP compatibility tuple. | Project implementation context; these documents do not replace the manufacturer datasheet. |

The official datasheet history identifies Rev. 1.9 (February 2024) and its recorded document changes. No separate BME680 errata document was identified in the official Bosch material reviewed for this ADR. This is **not proof that no erratum exists**; errata status remains UNVERIFIED and must be rechecked before board-specific integration. Do not silently substitute a rolling/latest datasheet, an unpinned source tree, or a forum post for the pinned primary sources. If the datasheet and reference API disagree, the datasheet governs normative device facts and the discrepancy must be resolved before changing the driver contract.

## 4. Alternatives and trade-offs

| Alternative | Complexity | Determinism / privacy / security | Power, latency, memory | Failure containment | Testability and operational burden |
|---|---|---|---|---|---|
| Reuse or wrap Bosch's C SensorAPI directly | Lower initial register-work effort; adds a C/FFI boundary to the Rust no_std path. | Reference behavior is source-visible; imported code expands the supply-chain and license surface. No human data is required. | No project-specific measurements are available; do not assume vendor code is smaller, faster, or lower power. | Vendor API error semantics would need translation into project HAL faults. | Good comparison oracle, but FFI, version pinning, integration, and future API drift add operational work. Rejected as the runtime implementation. |
| Reuse the BME280 driver or generic environmental event generator | Lowest initial code effort. | Deterministic output could still be semantically false: BME280 has no gas channel and a CO/CO2 generator is not a BME680 register model. | Not meaningfully comparable; no valid BME680 behavior is produced. | Cannot preserve BME680 variant, calibration, or gas flags; may silently misclassify unsupported values. | Easy to test but tests the wrong device contract. Rejected. |
| Integrate BSEC and expose IAQ/VOC or derived air-quality values | Highest integration and configuration scope. | Separate software/license and configuration requirements; introduces interpreted outputs outside the raw-only task. No human data is required, but the output can invite unsupported safety claims. | Power, latency, memory, and accuracy are UNVERIFIED for this project and target. | Requires a separate validity, calibration, and failure model not owned by this Issue. | Requires separate licensing, target, calibration, and evidence work. Rejected and explicitly out of scope. |
| Project-owned Rust driver with an optional raw gas channel and deterministic fixture | Moderate-to-high register-level implementation and maintenance effort. | Deterministic, bounded, and compatible with the project's no_std/HAL boundary; narrow project-owned code surface. No human data is collected. | Bus and polling bounds are explicit; actual power, latency, and memory use are NOT MEASURED on a target. | Typed transport/configuration/reset/timeout faults; independent gas flags; no stale-sample promotion. | Strong host/fault-injection testability; project owns future conformance maintenance. **Accepted.** |

The accepted design favors determinism, bounded memory and I/O, explicit failure containment, and testability over broad feature coverage. It does not claim better sensor accuracy, lower power, lower latency, or smaller memory use than the vendor API.

## 5. Decision

1. Add the separate `helmet-drivers-env-bme680` Rust crate and pin the supported identity to chip ID `0x61` and BME680 low-gas variant ID `0x00`. Reject BME280 identity `0x60`, BME688/high-gas variant ID `0x01`, and unknown identities before acquisition.
2. Support only the bounded subset implemented by this driver: I²C addresses `0x76`/`0x77` up to 3.4 MHz, and four-wire SPI mode 0 or 3 up to 10 MHz. Three-wire SPI, normal-mode scheduling, multiple gas profiles, and unbounded register operations are unsupported.
3. Use forced-mode acquisition with caller-supplied temperature/pressure/humidity oversampling and heater configuration. Do not silently choose a heater target, duration, or ambient-temperature estimate. Reject out-of-range configuration before bus writes.
4. Preserve the complete factory calibration image in its documented 23 + 14 + 5 byte block order (42 bytes total). Derive the existing FNV-1a 32-bit calibration identity from all 42 bytes. This identifier is non-cryptographic provenance metadata only; it is not an integrity, authenticity, or security check.
5. Decode the 17-byte FIELD0 block as raw channel values: 20-bit pressure ADC, 20-bit temperature ADC, 16-bit humidity ADC, and 10-bit gas ADC plus its range code, gas-valid flag, and heater-stable flag.
6. Extend the project environmental HAL with an optional `RawGasResistance` value carrying only raw ADC, range, gas-valid, and heater-stable fields. BME280 emits `None`; BME680 emits the raw gas field. A false gas flag makes only the gas channel unusable; it must not invalidate otherwise valid temperature, pressure, or humidity channels.
7. Keep transport, reset, invalid calibration, invalid configuration, conversion timeout, and recovery failures explicit. Never replay a previous sample as a new healthy observation.
8. Add deterministic synthetic FIELD0/calibration fixtures and host/simulator conformance. The fixture is not a physical sensor, calibration record, or measurement.

## 6. Failure-mode and effects analysis

| Trigger / failure | Observable signal | Local effect | Downstream effect if mishandled | Detection | Mitigation and recovery | Residual risk | Verification |
|---|---|---|---|---|---|---|---|
| Wrong part, unknown chip ID, or BME688 variant | Chip ID or variant ID differs from the accepted tuple | Driver cannot establish the expected register contract | Misdecoded bytes could appear as plausible environmental data | Read identity registers before configuration | Reject before acquisition; return a typed identity fault; require a separately reviewed driver for another part | Marking/counterfeit faults cannot be excluded by host software | Fake-register identity tests; physical part inspection remains UNVERIFIED |
| Missing, erased, partial, or malformed calibration | Incomplete block read, decode failure, all-zero/all-`0xFF` image | Calibration object is unavailable | A fabricated/default coefficient set could be mistaken for device provenance | Read all 23 + 14 + 5 bytes and validate the full image | Preserve all bytes; reject invalid calibration; reset/re-read only under bounded recovery; never synthesize coefficients | A plausible but incorrect real-device calibration requires physical plausibility checks | Block-layout, malformed-image, and stable-identity tests |
| Unsupported bus/configuration or invalid heater input | Address/mode/frequency/oversampling/heater/poll bound fails validation | No conversion is started | An unsupported electrical/configuration assumption could cause wrong or misleading data | Validate the complete configuration before any register write | Reject with a typed configuration fault; caller must supply corrected explicit settings | Board-level pull-up, level, rail, and timing compatibility is unknown | Boundary and negative configuration tests; no target electrical claim |
| Partial transfer, NACK, bus fault, reset failure | Adapter returns an error or reset/readback does not match | Current acquisition fails | Partial/stale bytes could be presented as a fresh sample | Typed adapter result and explicit reset/readback | Return a fault; discard partial payload; bounded recovery only; never replay a previous sample | Real bus signal integrity and intermittent wiring require target/HIL evidence | I²C/SPI fake-adapter fault injection and reset-failure tests |
| Conversion never completes, new-data is absent, or sample is stale | Measuring/new-data bits and bounded poll deadline | No new FIELD0 sample is available | A previous observation could be assigned a new timestamp and appear healthy | Poll the status and complete FIELD0 block with a bounded attempt/deadline policy | Return timeout/unavailable; do not relabel old bytes; recover only through explicit reset path | Real conversion timing varies with device/configuration/environment | Delayed-ready, timeout, and stale-data tests |
| Gas-valid or heater-stable flag is false | Independent raw status bits are false | Gas channel is present but unusable | Raw ADC could be misreported as resistance, IAQ, VOC, or exposure status | Decode and preserve both flags independently | Keep raw ADC/range visible with flags; mark only gas channel unusable; T/P/H validity remains independent | No gas accuracy, concentration, or exposure interpretation is established | All flag combinations; assert no derived gas/health output |
| Board rail, strap, pin, thermal, package, or assembly mismatch | Not observable from a host-only driver | Driver may not operate on a future board | Incorrect hardware assumptions could cause non-operation or unsafe integration | Exact-board design review and physical test, not host inference | Keep board/profile/BOM/activation UNSET; require a separate board-specific task and physical evidence | Physical electrical, thermal, EMC, and calibration behavior remains UNVERIFIED | No host test can satisfy this; future target/HIL/environmental test required |
| Synthetic fixture mistaken for hardware evidence | Fixture provenance says HOST/SIMULATED | Software test may be overinterpreted | False hardware, calibration, worker-safety, or environmental claim | Evidence classification and contract review | Mark HOST/SIMULATED only; never promote to TARGET_BUILD_VERIFIED or PHYSICAL_HIL_ACCEPTED | Misuse outside this repository remains possible | Manifest/docs checks and exact evidence-state assertions |

## 7. Verification matrix and acceptance boundary

| Verification layer | Required evidence in this Issue | Status boundary |
|---|---|---|
| Unit and contract | Exact identity/interface tuple; BME688 rejection; 42-byte calibration layout/identity; raw T/P/H/gas typing; independent gas flags; configuration bounds; timeout/reset/transport errors; BME280 compatibility | Host tests can establish software behavior only |
| Property/fuzz | No unbounded register length, malformed calibration, invalid enum/configuration, or parser panic; add only where a deterministic harness exists | Not a substitute for exact-head T1; any missing property/fuzz case remains a follow-up software gap, not a physical claim |
| Simulator/fault injection | Deterministic calibration/FIELD0 fixture; missing/invalid/stale data; gas flag combinations; bus failure; delayed-ready; reset failure | SIMULATED only |
| Renode | No exact BME680 board/device model is selected by this Issue | NOT APPLICABLE / NOT RUN; do not claim device emulation |
| Target firmware and HIL | Requires an exact board revision, module/order code, BSP, pin map, rails, interface straps, and approved physical evidence procedure | NOT RUN / UNVERIFIED; separate board-specific task |
| Environmental/calibration testing | Requires calibrated reference equipment, controlled environmental conditions, and an approved test method | NOT RUN / UNVERIFIED; no measurement accuracy claim |
| Human-participant, clinical, occupational-exposure, or regulatory assessment | No such activity or claim is part of this software driver | OUT OF SCOPE; applicable external ethics/legal/data-rights approvals remain mandatory for any later activity |

The implementation acceptance names are registered in Issue #982 and the canonical M4 task record: exact identity/interface tuple, BME688 rejection, stable calibration identity, typed raw channels, independent gas flags, fail-visible timeout/transport/reset recovery, pinned source/license/catalog roles, BME280 distinction, and no IAQ/VOC claim. Required CI evidence must be from the exact PR head; a skipped, stale, queued, or unrelated run is not a pass.

## 8. Implementation plan and dependencies

The implementation slice is registered as `M4-S12-BME680` in the canonical task fragment and Issue #982. Its dependencies are M4-ENTRY, M4-ENV-BME280, M4-DRIVER-CATALOG, M4-DRIVER-CONFORMANCE, M4-S12-GNSS-M10, M4-S6-WIZARD-SIM-ACTIVATION, and M4-S4-BSP-NRF-DONGLE (the latter owns the shared supported-matrix path). These task records are verified in the canonical graph.

Implementation order:
1. Establish the exact device/source/license tuple and raw-only contract.
2. Add the project-owned driver and typed optional gas field without changing BME280 semantics.
3. Add deterministic register/bus fixtures and explicit failure injection.
4. Register the driver and validate catalog/supported-matrix compatibility.
5. Run formatting, Clippy, BME680/BME280/HAL/simulator/conformance tests, documentation checks, and exact-head T1.

Later board integration must be a separate exact-board task. It must pin the selected order code/module, board revision, rails, interface straps, pin mapping, thermal environment, and applicable datasheet/errata set; then add board-specific electrical checks and physical evidence. Target firmware, physical calibration, HIL, gas exposure characterization, IAQ/VOC, and safety alarms are not accepted by this ADR.

## 9. Consequences and unresolved questions

- BME680 remains a distinct device driver; BME280 remains source-compatible with no gas channel.
- Raw ADC values and gas flags remain observable without implying compensation, gas resistance in ohms, IAQ, VOC, CO/CO₂ concentration, gas-leak detection, exposure limits, health status, or worker-safety status.
- The 42-byte calibration image is retained for provenance; FNV-1a collisions are possible and the ID must never be used as a cryptographic digest.
- The technical reference codes are recorded in the software contract only. No one has selected a physical package/order code, module, BOM population, board, supply rail, or wiring.
- The datasheet's component supply/interface limits do not prove a board's power sequencing, pull-ups, level compatibility, thermal behavior, or EMC.
- No separate official errata document was identified in this review; recheck the manufacturer source set before physical integration.
- The Bosch SensorAPI is comparison-only. No BSEC binary, proprietary algorithm, vendor firmware, or copied source is included.
- Power, latency, memory, gas response, environmental accuracy, and long-term drift are not measured by this software-only decision.

## 10. Review boundary

This ADR authorizes and records the software-only raw-driver design. It does not certify a sensor, board, protective helmet, physiological measurement, environmental exposure detector, medical function, regulatory status, or production system. External safety, privacy, legal, ethics, and data-rights prerequisites remain applicable to any later activity that crosses those boundaries.
