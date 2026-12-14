# Hardware platform and replaceability contract

**Status: ARCHITECTURE POLICY — HARDWARE-VENDOR NEUTRAL**

## 1. Compatibility is open by design

No manufacturer, MCU family, development board, sensor part number, radio, optical link, connector, or evaluation kit is a mandatory project-wide dependency.

The nRF52840-DK, MAX86140EVSYS#, DK-42686-P, and any later reference kit are examples/reference configurations for engineering evaluation only. They are not a whitelist, product BOM, or architectural lock-in. A compatible alternative may be added or substituted without owner approval solely because its manufacturer differs. Changes still require the same engineering, safety, interface, and evidence checks as every other implementation.

The project accepts:
- multiple vendors implementing the same sensor/device role;
- multiple MCU and board families behind a platform adapter;
- multiple transports and physical links behind link interfaces;
- multiple complete hardware profiles selected at build/deployment time;
- mixed-vendor assemblies and multiple instances of the same sensor role.

## 2. Layering and dependency direction

```text
Application / product behavior
        |
Domain algorithms and safety state machines
        |
Vendor-neutral data and device-role contracts
        |
Device drivers (one implementation per supported device/family)
        |
Bus / GPIO / timer / DMA / clock / power platform interfaces
        |
MCU + board support package (BSP) / RTOS HAL
        |
Physical components and interconnect
```

Higher layers depend only on stable project-owned contracts. Vendor-specific register maps, SDK types, pin numbers, peripheral handles, and board constants stay inside the corresponding driver or board-support crate. A device driver may depend on a platform interface; domain algorithms must not depend on a concrete driver or vendor SDK.

The existing `helmet-hal` PPG/IMU ports and raw-sample types are the application-facing sensor boundary. Physical drivers and the simulator implement those same ports. Preserve raw counts, timestamps, sequence numbers, configuration identity, and explicit fault/status semantics.

## 3. Device-role contracts, not part-number contracts

A sensor implementation is accepted by the role it fulfills, not by its commercial name. Examples:

- PPG / optical acquisition: raw channel observations, channel and LED-slot identity, acquisition configuration, timestamp, saturation/overflow and transport/device faults.
- IMU: raw three-axis acceleration and angular-rate observations, range/configuration identity, timestamp, FIFO/overrun and self-test status.
- Temperature, pressure, environmental, proximity, or other future sensors: new optional role contracts; do not overload an unrelated existing role.
- Link: byte/frame transport, bounded buffering, ordering, timeout, link state and explicit error/recovery semantics. IrDA, BLE, USB, wired serial, or another transport are implementations, not application protocol definitions.
- Platform: monotonic clock, GPIO, SPI/I2C/I3C/UART, DMA, interrupt/timer, watchdog, nonvolatile storage and power-control capabilities as required by a target.

Do not force every board to provide every capability. Declare capabilities explicitly and fail configuration validation when a selected product profile requires a missing capability. Optional capabilities remain optional; unsupported functions must not be silently emulated with unsafe behavior.

## 4. Adding a hardware implementation

1. Add a new driver/BSP crate or module with a descriptive vendor/model feature name; do not rename or rewrite the domain contract to match the device.
2. Pin the official datasheet, hardware revision, driver source/license, supported interfaces and relevant errata.
3. Add a machine-readable device descriptor/profile containing role, part/revision, bus/address or chip-select, clock and rail requirements, ranges/units, supported modes, interrupt/FIFO behavior, calibration needs, and explicit unknowns. Keep board pin mappings in the board profile, not in domain code.
4. Implement the existing role port (or propose a new versioned role contract when semantics genuinely differ).
5. Pass the shared contract/conformance suite: timestamps and sequence monotonicity, raw-value fidelity, configuration identity, saturation, missing/stale samples, bus errors, FIFO overflow, reset/recovery, bounded memory/latency and no stale replay.
6. Add simulator fixtures and deterministic recorded traces for normal and fault cases. Simulator success is software evidence only.
7. For physical use, complete the electrical/power/mechanical review and physical HIL for the exact assembled profile. Bind evidence to exact board, MCU, components, firmware, instruments and procedure.
8. Document supported profiles and limitations. Keep old implementations available unless there is a separate deprecation decision.

## 5. Replacing a component or platform

A replacement is a new profile/driver implementation, not a global part-number substitution. Compare the old and new device's units, range, noise, sample semantics, timing, FIFO, saturation, interrupt, calibration, power, logic levels, mechanical and lifecycle properties. Re-run contract, algorithm regression, fault-injection and HIL evidence relevant to the changed boundary.

A sensor with different range/noise/ODR must expose those differences in its descriptor/configuration. It must not pretend to have the old sensor's characteristics. Algorithms may consume normalized SI units only after a separately tested conversion layer; preserve raw source values and conversion metadata.

A new MCU/BSP must pass the platform capability and timing tests. A new link must pass transport conformance and preserve the application protocol, authentication, integrity and retry semantics. A physical component swap invalidates evidence that depended on the replaced component; unrelated software evidence may remain valid when its dependency graph proves independence.

## 6. Profiles and reproducibility

A hardware profile is data, not a compile-time assumption scattered through application code. Profiles should identify:
- profile ID and schema version;
- board/BSP and MCU family/revision constraints;
- each device role, vendor/model/revision and driver implementation;
- bus topology, addresses/chip-selects, pin map and clock constraints;
- power rails, sequencing, level translation and isolation;
- feature/capability set and unsupported roles;
- firmware/driver versions and calibration references;
- validation state: DESIGN_ONLY, SIMULATED, PHYSICALLY_VERIFIED, or DEPRECATED.

Unknown values remain explicitly unknown. Never synthesize serial numbers, lots, calibration IDs, measurements, or physical validation state. A profile can be used for software development without a physical serial number; a physical HIL manifest must identify the actual tested assembly.

## 7. Open-source contribution and licensing

New hardware support must not require permission from the original component vendor or project maintainer beyond normal repository contribution governance. Prefer public datasheets and documented interfaces. Keep vendor SDKs optional and isolated; do not make a proprietary SDK a dependency of core/domain crates. Record driver and SDK licenses, redistribution terms, attribution, firmware blobs, and any non-free tooling requirement. A contributor must be able to add an independently implemented driver using the public contracts.

## 8. Non-goals and safety boundaries

Hardware neutrality does not mean all parts are interchangeable or electrically safe. Connector shape, nominal voltage, bus name, or marketing compatibility is not sufficient. Every new profile still requires pin-level electrical analysis, power integrity, isolation/back-power review, thermal/mechanical review, security analysis, and evidence appropriate to its intended use.

No hardware profile or simulator result alone establishes physiological accuracy, clinical validity, PPE compliance, impact protection, eye safety, or production readiness.

## 9. Milestone and task dependency contract

Hardware neutrality applies to planning and execution dependencies as well as source-code imports:

- Candidate hardware research is informative unless a task explicitly requires a fact unique to that candidate. A reference candidate recommendation is never a substitute for an identified physical profile and is not a project-wide prerequisite.
- Hardware-neutral deliverables—including role contracts, HAL implementations, simulators, deterministic conformance suites, profile validators, evidence schemas, protocol engines, and conditional architecture research—MUST NOT depend on procurement, physical possession, a selected BOM, or physical HIL acceptance.
- A physical acceptance task MUST bind its results to one exact, reviewed profile and assembled instance. It MAY depend on generic software and evidence-contract tasks, but it MUST NOT impose a hardware dependency on unrelated software work.
- A new vendor, MCU, board, sensor, storage device, or link implementation is added as a separate driver/BSP/profile task that implements the existing role contract and passes shared conformance tests. It does not replace or silently redefine the project-wide contract.
- In the canonical task graph, `depends_on` represents a necessary deliverable prerequisite, not chronological ordering, convenience, or a recommendation. Keep physical acceptance gates downstream of their required software/evidence foundations and isolated from independent software tasks.
- If a product profile excludes an optional role or transport, record a profile-scoped not-applicable disposition with rationale; never claim that the excluded hardware was physically verified.


## 10. User-configurable profiles and support maturity

The product-level decisions and Dashboard/Gateway consequences are recorded in [ADR 0028](../adr/0028-universal-hardware-platform-and-fleet-operations.md). This section is the concise normative contract for hardware onboarding.

### 10.1 Separate design profiles from physical instances

A reusable hardware profile is not a physical device. Keep separate versioned records for:

- **Profile:** board/BSP, MCU constraints, component roles and instances, buses, pins, clocks, rails, capabilities, driver versions, limitations and explicit unknowns.
- **Device instance:** a logical or physical device enrolled against one immutable profile revision.
- **Assembly identity:** exact inspected board/component revisions, lots, serials and interconnect; populate only from real inspection.
- **Calibration artifact:** immutable procedure/result record bound to the exact component, profile, configuration and instrument.
- **Evidence manifest:** exact source/profile/firmware/instrument/procedure and observed test result.

Do not infer a physical identity, calibration, or verification state from a valid profile.

### 10.2 Compatibility maturity is multidimensional

The supported-hardware matrix must distinguish:

- CANDIDATE
- DESCRIPTOR_VALID
- CAPABILITY_COMPATIBLE
- DRIVER_IMPLEMENTED
- HOST_CONFORMANT
- TARGET_BUILD_VERIFIED
- SIMULATOR_VERIFIED
- PHYSICALLY_VERIFIED
- DEPRECATED

These are evidence dimensions, not interchangeable synonyms or an automatic linear promotion. In particular, a schema-valid profile is not electrically safe; a simulator pass is not physical HIL; and physical verification of one assembly does not generalize to every unit or profile revision.

### 10.3 User onboarding and activation

A user may create a custom profile even when no driver is available. The system must:

1. validate its versioned schema and report field-level errors;
2. resolve required device roles and BSP capabilities;
3. identify missing, incompatible, untrusted or unimplemented drivers;
4. check declared bus, pin, clock, rail, sequencing and isolation constraints;
5. show the exact support/evidence level and unresolved facts;
6. permit draft save and deterministic import/export; and
7. prevent activation when required safety, electrical, driver or trust constraints are unsatisfied.

Entering a part number does not create driver support. A new sensor role requires a new versioned role contract and conformance suite; do not coerce it into PPG or IMU.

### 10.4 Driver trust and platform interfaces

Driver catalogs are declarative and version-pinned. Embedded executable drivers are statically linked or explicitly build-time selected by default. The Gateway must not dynamically execute arbitrary user-uploaded driver code. Vendor SDKs, register maps and board constants stay in isolated driver/BSP packages. Shared interfaces expose only the required bounded bus/peripheral capabilities and typed fault semantics.

### 10.5 Dashboard and Gateway product boundary

The Dashboard evolves as the operator control plane for profile authoring, device inventory, compatibility, telemetry/trace inspection, diagnostics, maintenance/calibration records, configuration rollout/rollback, fleet events and reports. The local-first same-origin mode remains the default. Remote mode is opt-in and requires explicit transport security, identity scopes, audit, rate limits and secret handling.

The current Gateway remains synthetic/non-human operational data only. Implementing charts or device enrollment does not authorize raw physiological-data ingestion, participant activity, clinical interpretation, or emergency dispatch.

### 10.6 Replacement and evidence invalidation

A component replacement creates a new profile/driver revision. Compare role semantics, units, range, noise, timing, FIFO, saturation, calibration, power, logic levels, mechanical constraints and lifecycle. Invalidate or rerun only the evidence that depends on the changed component; preserve unrelated evidence only when the dependency graph proves independence. Never silently carry PHYSICALLY_VERIFIED or calibration status into a materially changed profile.


## 10. Second-vendor compile-only reference

ADR 0029 selects STMicroelectronics STM32U585CI, with STM32U585CIT6 (LQFP48) as the named order-code reference, for a second-vendor **compile-only BSP target**. The initial nRF52840 firmware baseline is retained.

This decision demonstrates an implementation path across Nordic and ST MCU families; it does not select a production board, pin map, clock tree, sensor wiring, battery, radio module or final helmet BOM. The STM32 BSP is not implemented or physically verified merely because the chip feature exists in the published HAL.

- Published Embassy STM32 HAL 0.5.0 documents the exact stm32u585ci chip feature. Issue #613 must prove the locked build against the repository's Rust toolchain and dependency graph.
- Vendor SDK/PAC types remain isolated in the STM32 BSP. Shared domain and role contracts must not import ST types.
- STM32U585CI does not provide an integrated BLE radio. BLE remains an optional external/integrated transport profile, not a mandatory MCU capability.
- The STM32U585 family exposes USART IrDA functionality, but this does not automatically replace the conditional nRF52840 TIMER/GPIOTE/PPI path in ADR 0011. Any alternative requires exact peripheral/pin/timing review and the applicable physical test.
- The support state for this target remains planned until the target build and profile tests pass; it remains physically unverified until an exact board and assembly pass the relevant HIL procedures.

Source and decision record: [ADR 0029](../adr/0029-device-integration-and-signal-processing.md).

## 11. Device integration, optional transports and signal-processing contract

[ADR 0029](../adr/0029-device-integration-and-signal-processing.md) is normative for the second-stage MCU/BSP, BLE/IrDA, power, local outputs, mechanical/electrical assembly, device identity, firmware updates, signal processing and per-profile resource evidence.

- nRF52840 remains the current software reference. STM32U585CI is only a second-vendor compile-only candidate until Issue #613 proves the exact pinned Rust toolchain, Embassy HAL/peripheral feature set, target build and dependency licensing. No physical board or production MCU is selected by the candidate record.
- BLE and IrDA are optional profile capabilities. Neither is required by every profile; an excluded transport is recorded as profile-scoped NOT_APPLICABLE rather than silently simulated.
- MCU BOR/PVD events are power-supervision inputs, not a battery charger, pack-protection circuit or fuel gauge. The external power path and cell lifecycle remain separate profile components with explicit unresolved values.
- LED, buzzer and haptic outputs are optional, local and fail-safe adapters. They do not prove that an operator perceived an alert or provide a certified emergency-alarm function.
- Drivers preserve raw observations and explicit faults. Signal quality, preprocessing, estimators, motion/fall candidates, fusion and alert policy are separate versioned stages with uncertainty and provenance.
- The operator Dashboard must preserve keyboard and screen-reader access, non-color status cues, English/Persian localization and right-to-left layout; RTL behavior is tested rather than inferred from translated strings.
- Resource values are labeled STATIC_BOUND, HOST_MEASURED, TARGET_MEASURED, SIMULATED or UNSET. Host/simulator evidence cannot be promoted to physical target evidence.
- Mechanical, optical, electrical, power, thermal, calibration, key-provisioning and update facts remain profile-specific. Unknown values stay UNSET until reviewed or measured on an identified assembly.
- These M4 software work packages do not modify physical M4 gates #80/#195/#196/#81 or M5 gates #82 onward.
