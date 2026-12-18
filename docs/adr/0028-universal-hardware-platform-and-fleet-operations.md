# ADR 0028 — Universal hardware platform, user-defined profiles, and fleet operations

- **Status:** ACCEPTED — ARCHITECTURE; SOFTWARE BASELINE PARTIALLY IMPLEMENTED; FOLLOW-UPS #742 AND #740 OPEN; PHYSICAL M4 NOT ACCEPTED
- **Date:** 2026-12-14
- **Decision Issue:** #606
- **Coordinating Epic:** #580
- **Milestone mapping:** M4 software work; independent of the physical M4 exit gate #81
- **Related decisions:** ADR 0006 (sensor contracts), ADR 0007 (MCU selection), ADR 0008 (wire protocol), ADR 0009 (privacy/retention), ADR 0010 (reversible hardware candidates), ADR 0011 (conditional IrDA SIR), ADR 0020 (sensor degradation), ADR 0021 (offline delivery), ADR 0022 (power lifecycle), ADR 0023 (non-human trace packages), ADR 0024 (milestone/evidence authority), ADR 0027 (preparatory data-rights inventory)
- **Related implementation foundation:** Issue #522 / PR history for HAL platform profiles; #517 evaluation-kit baseline; #391 non-human trace replay; #494 physical evidence contract; #504 M3 scope clarification.

## 1. Decision question

How should the project evolve from a hardware-neutral firmware/Gateway prototype into a platform that:

1. accepts compatible hardware from different vendors and MCU/board families;
2. lets an integrator describe their own hardware and use the system when an appropriate implementation exists;
3. distinguishes a described or simulated profile from a genuinely supported physical assembly;
4. provides one coherent operator Dashboard for profiles, devices, telemetry, diagnostics, configuration, calibration records, and fleet operations; and
5. remains safe, secure, privacy-preserving, reproducible, and maintainable as the number of hardware combinations grows?

## 2. Current evidence and limitations

The current repository already contains meaningful foundations:

- `crates/helmet-hal` defines typed raw PPG and IMU ports, timestamp/sequence/configuration metadata, explicit input status, and a deterministic simulator backend.
- `helmet-hal::platform` defines a vendor-neutral static board/processor/device profile, capability set, and profile validation contract.
- `docs/architecture/hardware-platforms.md` permits mixed-vendor assemblies, multiple MCU families, multiple instances, and separate drivers/BSPs.
- `firmware/src/platform.rs` currently declares only the Renode nRF52840 DK simulator profile. It exposes GPIO output and has zero installed sensor descriptors.
- `firmware/README.md` explicitly describes the current firmware target as a software-only scaffold. No physical sensor driver is claimed.
- ADR 0010 records a reversible laboratory candidate set. It does not select a production BOM or prove procurement, assembly, electrical compatibility, or physical support.
- The Dashboard now includes an immutable Profile Registry and Profile Builder, declarative compatibility preview, explicit native-resolver invocation, profile import/export, device inventory, diagnostics, telemetry/trace inspection, non-clinical configuration rollout, and fleet-event/reporting foundations.
- The Profile Builder still has no authoritative Driver Catalog discovery/selection API. Manually entered driver IDs/versions remain declarations, not proof of a trusted installed driver; this is the open integration follow-up #742.
- Local CSV/XLSX and existing Parquet Trace Package intake is not yet available in the Dashboard. The focused non-human import/replay UI is tracked separately in #740.

Therefore, the existence of a profile struct, registry record, catalog manifest, or candidate part number must not be reported as physically supported hardware or plug-and-play operation.

### 2.1 Verified implementation evidence (updated 2026-12-18)

The following software work is merged on the default branch. Each CI reference is for the exact PR head, not a later or unrelated main commit.

| Area | Issue / PR | Exact PR head | Merge commit | Exact-head CI |
|---|---|---|---|---|
| Hash-bound configuration rollout and rollback | #599 / [PR #730](https://github.com/mojtaba-arvin/health-monitoring-helmet/pull/730) | `5d059758c8ce2a02b5db722cd4e22943e26484da` | `fd0199a2820667459244e1a9dea7d1729794a380` | [ci-pr #50001531914](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/50001531914) success |
| Explicit opt-in TLS remote Gateway deployment | #601 / [PR #727](https://github.com/mojtaba-arvin/health-monitoring-helmet/pull/727) | `6a0490e9e8f57df9972f1c923fa0aaf6695d9010` | `901ba40ebe959ef696eaacd25785d5d0e5b7ecb7` | [ci-pr #49994577509](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/49994577509), [ci-docs #49994577668](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/49994577668) success |
| Deduplicated fleet events and operational reporting | #602 / [PR #731](https://github.com/mojtaba-arvin/health-monitoring-helmet/pull/731) | `1904d339807c53f2efe3cc7850c4fd9c218bd3bb` | `28a3f98b235474e0743f4f1f4776e4c00c02bb67` | [ci-pr #50003630767](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/50003630767) success |
| Hardware-profile and driver-trust threat model | #607 / [PR #709](https://github.com/mojtaba-arvin/health-monitoring-helmet/pull/709) | `f322e12069e28d81bdcaa1aaabb7a51e015c3127` | `a5bac27d7ee7eb99f2f845161d4ebc986df69d60` | [ci-pr #49717635404](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/49717635404), [ci-docs #49717635403](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/49717635403) success |
| Branch/commit validators and PR CI enforcement | #741 / [PR #741](https://github.com/mojtaba-arvin/health-monitoring-helmet/pull/741) | `dc4d25883695c51e280f0cadda9d0a3f95e81fa8` | `fba865601892f2785955227e3842ab4dc707eafb` | [ci-pr #50219178184](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/50219178184), [ci-docs #50219178120](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/50219178120) success |

The #599 tests cover immutable hash-bound rollouts, rollback, idempotency, concurrent duplicate drafts, expiry, authorization and stale device revisions. #601 tests cover remote-mode configuration, host/origin checks, proxy trust and fail-closed startup policy. #602 tests cover deduplication, acknowledgement, tenant/device-scoped reports, redaction, bounded retry, escalation and quiet hours. #607 tests cover malformed profiles, signed-manifest tampering and package/blob hash mismatches.

A code review on 2026-12-18 identified follow-up regression coverage/robustness work: #748 addresses atomic outbox claiming under concurrent dispatchers; #749 adds a real TLS handshake and certificate-loading tests; #750 adds trust-root revocation, mutation and device-isolation tests. These are explicit follow-ups, not evidence that the existing merged PRs failed their recorded CI.

### 2.2 Current software boundary

- Profile Registry and native compatibility resolution exist, but authoritative Driver Catalog-to-Profile Builder integration is not complete (#742).
- The built-in Rust Driver Catalog is intentionally empty until a reviewed driver is qualified. Empty catalog is the correct result; do not insert a synthetic or unreviewed driver to make the UI appear populated.
- Dashboard non-human trace-file import and mapping/replay workflow remains open (#740); the existing #391 CLI/package/replay implementation is the canonical package contract and must be reused.
- Software implementation/CI evidence does not establish a physical assembly, target-board timing, electrical compatibility, sensor calibration, HIL, clinical validity or production readiness.


## 3. Decision

### 3.1 Hardware neutrality is a product invariant, not a plug-and-play promise

No vendor, MCU family, board, sensor part number, radio, optical link, connector, or evaluation kit is a mandatory project-wide dependency. Multiple vendors may implement the same role; mixed-vendor profiles and multiple instances are permitted.

A replacement is a new profile/driver/BSP implementation, not a global part-number substitution. It must preserve the project-owned role contract while accurately exposing its own ranges, units, timing, noise, FIFO, saturation, calibration, power, logic-level, mechanical and fault behavior.

A profile is compatible only when its required capabilities and constraints are satisfied. Connector shape, nominal voltage, bus name, marketing compatibility, or a matching product category is insufficient. Missing critical electrical, timing, safety, or driver facts remain unknown and prevent activation where they are required.

### 3.2 Separate profile, device instance, assembly, calibration, and evidence

These are distinct records with independent identities and lifecycles:

- **Hardware profile:** a reusable design/configuration description. It identifies board/BSP and MCU constraints, component roles and models, bus topology, pins, clocks, rails, sequencing, capabilities, driver versions, and known limitations. It does not claim that a physical item exists.
- **Device instance:** one logical or physical device enrolled in the Gateway. It references a profile revision and may carry a pseudonymous device ID, firmware/driver versions, and lifecycle state.
- **Assembly identity:** the exact inspected physical board and component revisions/lots/serials and interconnect. It is recorded only from real inspection; unknown fields remain unknown.
- **Calibration artifact:** an independently versioned record bound to the exact sensor, profile, configuration, procedure, instrument and validity context. A profile description is not a calibration certificate.
- **Evidence manifest:** an immutable record of a named test run, exact source/configuration, environment, instruments and observed result. A profile cannot self-assert physical verification.

Do not place private keys, credentials, personal information, raw health data, or supplier/customer secrets in public profile documents.

### 3.3 Define explicit compatibility and support maturity states

The project will expose these separate evidence levels:

1. **CANDIDATE** — named in research or an ADR; no machine-readable descriptor is necessarily present.
2. **DESCRIPTOR_VALID** — the device/profile metadata passes the versioned schema and structural checks.
3. **CAPABILITY_COMPATIBLE** — the declared profile satisfies the selected application's required roles and platform capabilities. This is a software compatibility result, not electrical proof.
4. **DRIVER_IMPLEMENTED** — a version-pinned driver/BSP implementation exists behind the project-owned interface.
5. **HOST_CONFORMANT** — the implementation passes the reusable host-side role, fault, and property conformance suite.
6. **TARGET_BUILD_VERIFIED** — the exact firmware/driver/profile combination builds for its declared target/toolchain.
7. **SIMULATOR_VERIFIED** — deterministic simulation covers the profile or declared subset. Simulation is not target hardware or physical evidence.
8. **PHYSICALLY_VERIFIED** — the exact assembled profile and instance passed the applicable physical procedures with identified instruments and accepted manifests.
9. **DEPRECATED** — no longer recommended for new configurations; existing records and evidence remain traceable.

These states are not interchangeable and are not a single automatic ladder. For example, a host-conformant driver may not yet have a simulator model; a simulator profile may contain no real drivers. The generated compatibility matrix must show each dimension separately. A device is not advertised as physically supported until the exact profile-specific physical evidence is accepted. Physical verification does not imply clinical validity, PPE certification, safety certification, or production readiness.

### 3.4 Hardware profiles are versioned data and must be validated before activation

Introduce a versioned machine-readable profile schema and device-driver manifest. The schema must distinguish design-time profile fields from instance/evidence fields, represent multiple device instances, and preserve explicit unknowns.

Validation is staged:

1. schema and canonical-serialization validation;
2. profile-to-application capability resolution;
3. driver catalog and exact-version resolution;
4. pin/bus/resource conflict checks;
5. declared electrical and power-domain constraint checks;
6. firmware build compatibility;
7. simulator/host conformance evidence;
8. physical acceptance where the intended use requires it.

Missing required fields, unsupported roles, ambiguous bus assignments, conflicting pins/resources, untrusted drivers, or incompatible versions fail closed. Optional roles remain optional and are reported as unavailable; they must never be silently emulated.

Profiles are immutable revisions once used by a device or evidence manifest. Editing a profile creates a new revision. Migration is explicit and deterministic; a migration must not invent hardware facts or silently carry forward a physical-validation state.

### 3.5 User-defined hardware follows an honest onboarding path

An integrator must be able to:

1. create a profile from a catalog template or from a custom board/device description;
2. add one or more sensor/link/power components and their real interface constraints;
3. save a draft with unresolved fields explicitly marked;
4. validate the schema and receive field-level errors;
5. resolve required platform capabilities and available driver versions;
6. see which roles/features are supported, unsupported, optional, or awaiting a driver;
7. export/import the versioned profile and its provenance;
8. bind a profile to a device instance only after required compatibility checks pass; and
9. see exactly which verification level has been reached.

A user may describe an arbitrary hardware model even when no driver exists. The system must preserve the description and explain the missing implementation; it must not claim that entering a part number makes the hardware usable. A new sensor role requires a new versioned role contract and conformance suite rather than coercing unrelated data into PPG or IMU.

### 3.6 Driver and BSP extension model is reviewed and bounded

Drivers implement project-owned role ports and depend inward on portable bus/peripheral interfaces. Vendor SDKs, register maps, pin constants and device-specific quirks stay in isolated driver/BSP packages. Domain/core code must not depend on vendor SDKs.

The driver catalog is declarative metadata. It records exact source/version/hash, device/revision compatibility, roles, buses, platform capabilities, toolchain constraints, dependencies, licenses, firmware blobs, limitations, and conformance status.

**Firmware drivers are statically linked or explicitly build-time selected by default.** The Gateway must not accept arbitrary executable driver uploads or dynamically execute untrusted plugins. Driver selection is allowlisted, version-pinned, provenance-checked and auditable. Any future dynamic loading requires a separate threat model and ADR.

Portable platform interfaces will cover only the resources needed by declared drivers, including SPI, I2C, I3C where supported, UART, GPIO, interrupt, timer/capture, DMA, monotonic time, watchdog, nonvolatile storage and power-control hooks. Capabilities are optional and explicit; a board does not have to implement every interface.

### 3.7 Acquisition preserves raw provenance and makes timing/faults explicit

The acquisition layer must support multiple instances and profile-specific schedules without imposing universal sample rates or timing values. Each observation retains source device/role, raw value, timestamp/clock domain, sequence, active configuration, validity/fault state and conversion metadata.

Buffer capacity, backpressure, missed deadlines, FIFO overflow, clock drift, reset, saturation, stale samples and bus failures must be explicit. A failed or missing sample is never converted into a plausible healthy value. Any normalized-unit conversion is a separately tested transformation that preserves raw source data and conversion provenance.

### 3.8 Calibration is a first-class lifecycle, not a hidden configuration field

Calibration records are versioned and immutable, bound to exact component/profile/configuration and procedure identities, and include units, coefficients, uncertainty, instrument/procedure provenance, validity and revocation state. Missing, expired, revoked or mismatched calibration must remain visible and may prevent functions that require calibration from being enabled.

Software fixtures can test calibration schema and transformations; they cannot create physical calibration certificates or prove sensor accuracy. Replacing a sensor, changing relevant optical/mechanical geometry, or changing the calibration-dependent configuration invalidates the dependent calibration evidence.

### 3.9 Dashboard becomes the operator control plane

Preserve the current local-first, same-origin Dashboard and its fail-safe stale/unavailable behavior. Extend it in independently testable slices:

- **Hardware catalog and profile builder:** create, import/export, validate, compare and version user profiles.
- **Device inventory:** enroll, group, identify, assign profiles, inspect versions, track lifecycle, and decommission devices.
- **Compatibility view:** show required/missing roles, drivers, capabilities, conflicts, and support maturity.
- **Telemetry workstation:** time-series views, per-channel selection, event overlays, sequence gaps, stale/fault markers and trace provenance. Raw physiological streams remain disabled unless a separate approved data policy and implementation exists.
- **Diagnostics and maintenance:** component communication, sample freshness, bus/FIFO/clock/power faults, self-test state, calibration expiry and evidence links. Read-only diagnostics are the default.
- **Configuration operations:** draft, validate, stage, apply, acknowledge and rollback versioned configurations. Every operation is device-scoped, idempotent and audited. Unsafe remote actuation and unvalidated physiological thresholds are excluded.
- **Fleet events and reporting:** deduplicate/acknowledge operational faults, show delivery failures, and produce bounded, redacted, provenance-bearing reports.
- **Identity and access:** retain local single-operator mode while adding explicit user/device/profile scopes and tenant isolation where multi-user operation is enabled.

A Dashboard status, self-test, or acknowledgement must not erase the underlying fault or be presented as a clinical determination.

### 3.10 Local-first remains the default; remote operation is explicit opt-in

The default Gateway remains loopback/local-first. Remote deployment is a separate profile requiring TLS/mTLS as appropriate, explicit host/origin policy, trusted proxy configuration, scoped identity, rate limits, secure secret sources, audit, backup/restore procedures and hardened health endpoints. No remote listener is opened by default.

Multi-user authorization must cover every read, replay, configuration, diagnostic, export and administrative operation. Tenant/device scope is enforced in the service layer, not merely hidden in UI controls. Audit events record actor, target, action, result and correlation metadata without tokens or raw health data.

### 3.11 Privacy, safety, and evidence boundaries remain unchanged

The current Gateway remains limited to synthetic/non-human operational data. Raw physiological data ingestion, storage, export or remote delivery does not become permitted merely because telemetry charts are implemented. Any change requires a separately justified data-flow, privacy, retention, access and data-rights decision plus applicable external authorization.

No new profile or driver enables numeric physiological thresholds, diagnostic behavior, confirmed-fall classification, emergency dispatch, worker-performance scoring, participant activity, or clinical claims. Local alerting remains independent of network connectivity. Configuration errors must fail safe and preserve active fault/alert semantics.

Physical verification remains profile- and assembly-specific under #80, #195, #196 and #81. This software roadmap neither replaces nor closes those Issues. M5 remains gated by #82 and its ethics/data-rights and preregistration requirements.

### 3.12 Replacement and deprecation preserve history

A replacement component creates a new descriptor/driver/profile revision. The compatibility report compares units, range, noise, sample semantics, timing, FIFO, saturation, calibration, power, logic levels, mechanical constraints and lifecycle. Evidence depending on the replaced component is invalidated or re-run; unrelated evidence may remain valid only when its dependency graph proves independence.

Deprecation does not delete old profiles, device history, manifests or source revisions. A migration must identify affected devices, configuration, calibration, driver and evidence records.

## 4. Consequences and implementation work

The decision is implemented through the child Issues of Epic #580:

| Area | Issues |
|---|---|
| Architecture and profile schema/validation | #606, #581, #582 |
| Profile registry and user onboarding | #583, #584 |
| Driver catalog, trust and portable buses | #585, #586, #587 |
| Reference PPG/IMU adapters | #588, #589, #590, #591 |
| Acquisition, calibration and simulation | #592, #593, #594 |
| Reusable conformance and support matrix | #595, #604 |
| Device inventory, telemetry and maintenance | #596, #597, #598 |
| Configuration, identity, remote operation | #599, #600, #601 |
| Fleet events, privacy lifecycle and threat model | #602, #603, #607 |
| Contributor and user documentation | #605 |

The canonical task graph maps these 27 work packages to M4 software tasks. They are not dependencies of the physical M4 exit gate unless a later, explicit requirement demonstrates that relationship. Their shared prerequisite is the accepted architecture decision and the existing M4 software entry boundary.

## 5. Alternatives considered

- **One mandatory reference BOM:** rejected. It would turn a reversible laboratory candidate into vendor lock-in and prevent mixed-vendor/custom profiles.
- **Claim universal plug-and-play compatibility:** rejected. Mechanical, electrical, timing, power, driver, calibration and evidence differences make this unsafe and technically false.
- **Allow users to upload arbitrary executable drivers:** rejected. It creates an unbounded code-execution and supply-chain trust boundary, especially for remote or multi-user Gateway deployments.
- **Keep every profile as a compile-time constant:** rejected as the only user-facing model. Static firmware descriptors remain useful for embedded builds, but users need versioned data, import/export, validation and a registry.
- **Make remote/cloud operation the default:** rejected. The current local-first privacy and same-origin security boundary remains the default.
- **Put all telemetry and calibration into one generic dashboard page:** rejected. Profiles, physical instances, operational events, raw traces, calibration and physical evidence have different data sensitivity and lifecycle rules.
- **Treat simulator or CI success as physical support:** rejected by ADR 0024 and the existing physical evidence contract.

## 6. Open decisions and explicit non-decisions

The following remain unresolved and must not be inferred from this ADR:

1. The exact physical helmet assembly, production MCU/board, component revisions, interconnect and mechanical/optical design.
2. Whether IrDA SIR is part of any selected product profile or is NOT_APPLICABLE for that profile.
3. Exact acquisition rates, timing budgets, memory/CPU limits, LED settings, filters, ranges, thresholds and calibration procedures.
4. Which additional sensor roles (for example temperature, pressure or environmental sensing) belong in the approved product scope.
5. Whether remote/multi-tenant deployment is required for the first product release, and the final identity-provider/deployment topology.
6. Any policy authorizing raw physiological data ingestion or human-data processing; current synthetic/non-human Gateway scope remains in force.
7. Applicable regulatory, occupational safety, PPE, privacy, legal, ethics, consent and data-rights determinations for a real deployment or study.

Resolve engineering questions with source-backed ADRs, tests and explicit assumptions. External approvals remain with their competent authorities. Do not invent physical identity, calibration, performance, procurement or scientific evidence.

### 6.1 Decision register — resolved, profile-scoped, and externally pending

| Topic | Architecture-level decision | Remaining evidence / disposition |
|---|---|---|
| Product profile and assembly | Hardware-neutral, versioned profiles; no mandatory BOM or vendor. Profile description, device instance, physical assembly and evidence are separate records. | No production or laboratory assembly is selected or evidenced. Exact board, sensors, interconnect, revisions/lots, mechanical/optical design and actual device identity remain unselected pending a real product/profile decision and inspection (#80). |
| Driver selection | Catalog is metadata-only, exact-version pinned, trust-checked and non-executable. Firmware drivers remain statically linked/build-time selected. | Builder integration is open in #742. Empty built-in catalog remains intentional until reviewed driver evidence exists. |
| Transport | Local-first/loopback is the default. Remote Gateway API access is explicit opt-in with TLS, exact host/origin allow-lists and trusted-proxy/mTLS controls as applicable (#601). | Product sensor/device link transport is profile-scoped. No project-wide BLE, USB, UART, IrDA or radio choice is made. #196 is conditional on whether a selected profile includes IrDA SIR. |
| Power | Vendor-neutral power lifecycle and safe unknown handling are accepted at architecture level (ADR 0022). | Rails, battery, charger, protection, supervisor, thresholds, transient envelopes and measured power budget are profile-specific and unverified until #80/#195 physical evidence. No universal numeric values or BOM are selected. |
| Acquisition timing | Timestamp/clock-domain, sequence, status, FIFO/backpressure and fault provenance are explicit; schedules are profile-specific. | Sample rates, timing tolerances, interrupt latency, clock accuracy, memory/CPU budget and target deadlines remain unknown until an exact target/profile and measured evidence exist. No universal rate or deadline is asserted. |
| Calibration | Calibration is a separate immutable, versioned artifact bound to component/profile/configuration/procedure/instrument and validity/revocation context. | No calibration procedure, coefficients, uncertainty, instrument or certificate is selected or claimed. Values require actual sensor/profile-specific calibration evidence. |
| Physical acceptance | Physical verification is profile/assembly-specific and cannot be inferred from host CI or simulation. | #80 and #195 remain open for external operator/instrumented runs. #196 requires a passing physical manifest only if the selected profile includes SIR; otherwise a documented profile-scoped NOT_APPLICABLE disposition. #81 runs only after #80/#195 pass and #196 is resolved. |
| Human-data and scientific scope | Synthetic/non-human operational data only; no raw human-data intake or clinical/safety claims. | M5 #82–#88 and applicable ethics/data-rights approvals remain separate; this ADR does not authorize participant collection or human-data processing. |

The open profile-specific values are deliberate unknowns, not missing universal defaults. Do not populate them with guessed rates, thresholds, battery limits, sensor identities, calibration coefficients or protocol parameters.


## 7. Review and supersession

This ADR supersedes no existing sensor, protocol, privacy, power, IrDA, milestone, ethics or evidence decision. It refines the implementation direction of the hardware-neutral contract. A material change to profile activation, executable plugin trust, remote exposure, health-data processing or safety behavior requires a new ADR and corresponding tests before implementation.
