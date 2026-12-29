# ADR 0037: BME680 low-gas raw-register driver contract

- **Status:** Accepted for the software-only driver contract
- **Date:** 2026-12-29
- **Issue:** #982
- **Builds on:** ADR 0006, ADR 0020, ADR 0029, ADR 0030
- **Scope:** One source-pinned BME680 low-gas driver and its raw environmental HAL/simulator contract. This ADR does not select a physical board, module population, gas interpretation, or safety function.

## 1. Decision question and boundary

How should the repository add BME680 support without conflating it with BME280, importing an unreviewed vendor runtime, inventing a board-level selection, or turning a raw gas ADC value into an unsupported air-quality or safety claim?

This is a software architecture decision only. The project is authorized to implement the host-testable driver and deterministic simulator fixture. Physical procurement, board population, target activation, calibration, HIL, and any human/environmental exposure claim remain outside this decision.

## 2. Source evidence and limitations

Sources reviewed on 2026-12-29:

| Source | Exact revision and supported facts | Design consequence |
|---|---|---|
| Bosch Sensortec, **BME680 Datasheet**, document **BST-BME680-DS001-09**, Rev. **1.9**, February 2024. [Official PDF](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme680-ds001.pdf) | Device identity, register map, raw FIELD0 fields, calibration blocks, interface modes, and component electrical limits. The document lists technical reference codes 0 273 141 229 and 0 273 141 312. | Pin the exact datasheet revision. Treat the two codes as source references only; no board BOM or procurement choice is made here. |
| Bosch Sensortec, **BME68x SensorAPI**, v4.4.8, immutable commit [80ea120a8b8ac987d7d79eb68a9ed796736be845](https://github.com/boschsensortec/BME68x_SensorAPI/tree/80ea120a8b8ac987d7d79eb68a9ed796736be845), **BSD-3-Clause**. | Reference implementation for variant identification, calibration-block interpretation, FIELD0 decoding, gas range, and gas/heater status bits. | Use only as a pinned comparison source. The project Rust driver is independently implemented; no Bosch source is copied or linked. Preserve the license reference in the source manifest. |
| Bosch Sensortec, **BME680 Application Note**, document **BST-BME680-AN014-06**, Rev. **1.6**, September 2020. [Official PDF](https://www.bosch-sensortec.com/media/boschsensortec/downloads/application_notes_1/bst-bme680-an014.pdf) | Describes a production-oriented post-soldering self-test flow, including reset, identity/trimming checks, and plausibility checks. | A physical post-soldering self-test is a separate board/manufacturing activity; a host fixture cannot satisfy it. |
| Project ADRs 0006, 0020, 0029, and 0030. | Define project-owned sensor roles, raw/fault semantics, hardware evidence boundaries, and the profile/device/driver/BSP compatibility tuple. | Keep device registers behind the project HAL and keep implementation, simulation, target build, and physical evidence as separate states. |

The official datasheet history identifies Rev. 1.9 (February 2024) and its recorded document changes. No separate BME680 errata document was identified in the official Bosch material reviewed for this ADR. This is **not proof that no erratum exists**; errata status remains UNVERIFIED and must be rechecked before board-specific integration. Do not silently substitute a rolling/latest datasheet or forum post for the pinned primary sources.

## 3. Alternatives and trade-offs

| Alternative | Advantages | Costs and failure risks | Decision |
|---|---|---|---|
| Reuse or wrap Bosch's C SensorAPI directly | Closest source-level comparison; broad vendor-maintained behavior. | Adds a C integration/FFI boundary to the Rust no_std driver path; broadens the imported surface and its maintenance/license obligations; its compensated outputs exceed this raw-only scope. | Rejected as the runtime implementation. Keep the exact BSD-3-Clause revision as comparison evidence only. |
| Reuse the BME280 driver or generic environmental event generator | Lowest initial implementation effort and existing environmental plumbing. | BME280 has no gas channel; a generic CO/CO2 generator is not a BME680 register model. This would erase variant identity, gas-valid/heater-stable flags, and calibration provenance. | Rejected; it would misrepresent device behavior. |
| Integrate BSEC and expose IAQ/VOC or derived air-quality values | Vendor-supported higher-level processing exists for some use cases. | Separate software/license and configuration requirements; requires a distinct evidence and calibration basis; changes raw acquisition into an interpretation/claim outside this Issue. | Rejected and explicitly out of scope. |
| Project-owned Rust driver with an optional raw gas channel and deterministic fixture | Preserves no_std/HAL boundaries, typed fault behavior, deterministic host tests, and an honest raw-only evidence boundary. | More register-level code and conformance maintenance; no compensated values or physical performance claims are provided. | **Accepted.** |

The accepted design favors determinism, bounded memory and I/O, explicit failure containment, and testability over broad feature coverage. It does not claim better sensor accuracy, lower power, or lower latency than the vendor API.

## 4. Decision

1. Add the separate `helmet-drivers-env-bme680` Rust crate and pin the supported identity to chip ID `0x61` and BME680 low-gas variant ID `0x00`. Reject BME280 identity `0x60`, BME688/high-gas variant ID `0x01`, and unknown identities before acquisition.
2. Support only the bounded subset implemented by this driver: I²C addresses `0x76`/`0x77` up to 3.4 MHz, and four-wire SPI mode 0 or 3 up to 10 MHz. Three-wire SPI, normal-mode scheduling, multiple gas profiles, and unbounded register operations are unsupported.
3. Use forced-mode acquisition with caller-supplied temperature/pressure/humidity oversampling and heater configuration. Do not silently choose a heater target, duration, or ambient-temperature estimate. Reject out-of-range configuration before bus writes.
4. Preserve the complete factory calibration image in its documented 23 + 14 + 5 byte block order (42 bytes total). Derive the existing FNV-1a 32-bit calibration identity from all 42 bytes. This identifier is non-cryptographic provenance metadata only; it is not an integrity, authenticity, or security check.
5. Decode the 17-byte FIELD0 block as raw channel values: 20-bit pressure ADC, 20-bit temperature ADC, 16-bit humidity ADC, and 10-bit gas ADC plus its range code, gas-valid flag, and heater-stable flag.
6. Extend the project environmental HAL with an optional `RawGasResistance` value carrying only raw ADC, range, gas-valid, and heater-stable fields. BME280 emits `None`; BME680 emits the raw gas field. A false gas flag makes only the gas channel unusable; it must not invalidate otherwise valid temperature, pressure, or humidity channels.
7. Keep transport, reset, invalid calibration, invalid configuration, conversion timeout, and recovery failures explicit. Never replay a previous sample as a new healthy observation.
8. Add deterministic synthetic FIELD0/calibration fixtures and host/simulator conformance. The fixture is not a physical sensor, calibration record, or measurement.

## 5. Failure analysis and controls

| Failure condition | Detection | Required control | Software verification / residual boundary |
|---|---|---|---|
| Wrong device or BME688 variant | Chip ID and variant ID readback | Reject before configuration; do not alias related parts | Fake-register identity tests. Physical counterfeit/marking inspection remains unverified. |
| Missing, erased, or malformed calibration | Read all three calibration blocks; reject all-zero/all-`0xFF` images and decode errors | Preserve all 42 bytes and fail visibly; never synthesize coefficients | Calibration-layout and identity tests. Plausibility of a real device's calibration requires physical evidence. |
| Unsupported bus/configuration or invalid heater input | Validate address, bus mode/frequency, oversampling, heater and poll bounds | Reject before bus writes; no implicit defaults | Boundary and negative configuration tests. Electrical compatibility still depends on a selected board. |
| Partial transfer, NACK, bus fault, reset failure | Typed adapter error and explicit reset/readback result | Return a fault; no partial sample and no stale replay | I²C/SPI fake-adapter fault injection. Real bus timing and signal integrity require target/HIL evidence. |
| Conversion never completes or data is stale | New-data/measuring status and bounded poll count/deadline | Return timeout/fault; never relabel the prior FIELD0 block as current | Deterministic timeout, delayed-ready, and stale-data tests. Real conversion timing remains device/temperature dependent. |
| Gas-valid false or heater-stable false | Preserve the two independent sensor flags | Keep raw ADC visible but mark gas channel unusable; do not fabricate resistance or air-quality status | Independent flag-combination tests; no gas accuracy claim. |
| Board rail, strap, pin, thermal, or assembly mismatch | Not observable from a host-only driver contract | Keep board-specific activation UNSET/UNVERIFIED; require a separate profile/BOM and physical review | No host test can prove this. Exact-board electrical and thermal checks are separate. |
| Synthetic fixture mistaken for hardware evidence | Evidence provenance and fixture labeling | Mark HOST/SIMULATED only; never promote to TARGET_BUILD_VERIFIED or PHYSICAL_HIL_ACCEPTED | Manifest and documentation checks; physical acceptance remains blocked. |

## 6. Implementation and acceptance plan

The implementation slice is registered as `M4-S12-BME680` in the canonical task fragment and Issue #982. Its acceptance tests cover exact identity/interface tuple, BME688 rejection, complete calibration identity, typed raw channels, independent gas flags, timeout/transport/reset faults, source/license/catalog pins, distinction from BME280, and absence of IAQ/VOC claims.

Required software verification includes the BME680 fake-register/I²C/SPI tests, BME280 regression tests, common HAL and driver-conformance tests, deterministic environmental simulator tests, catalog and supported-matrix validation, formatting, Clippy, and exact-head T1. A skipped, stale, queued, or unrelated workflow is not evidence of success.

Later board integration must be a separate exact-board task. It must pin the selected order code/module, board revision, rails, interface straps, pin mapping, thermal environment, and applicable datasheet/errata set; then add board-specific electrical checks and physical evidence. Target firmware, physical calibration, HIL, gas exposure characterization, IAQ/VOC, and safety alarms are not accepted by this ADR.

## 7. Consequences and unresolved questions

- BME680 remains a distinct device driver; BME280 remains source-compatible with no gas channel.
- Raw ADC values and gas flags remain observable without implying compensation, gas resistance in ohms, IAQ, VOC, CO/CO₂ concentration, gas-leak detection, exposure limits, health status, or worker-safety status.
- The 42-byte calibration image is retained for provenance; FNV-1a collisions are possible and the ID must never be used as a cryptographic digest.
- The technical reference codes are recorded in the software contract only. No one has selected a physical package/order code, module, BOM population, board, supply rail, or wiring.
- The datasheet's component supply/interface limits do not prove a board's power sequencing, pull-ups, level compatibility, thermal behavior, or EMC.
- No separate official errata document was identified in this review; recheck the manufacturer source set before physical integration.
- The Bosch SensorAPI is comparison-only. No BSEC binary, proprietary algorithm, vendor firmware, or copied source is included.

## 8. Review boundary

This ADR authorizes and records the software-only raw-driver design. It does not certify a sensor, board, protective helmet, physiological measurement, environmental exposure detector, medical function, regulatory status, or production system. External safety, privacy, legal, ethics, and data-rights prerequisites remain applicable to any later activity that crosses those boundaries.
