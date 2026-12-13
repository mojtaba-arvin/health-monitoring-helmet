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
