> **Superseded by the full-scope coverage map:** This earlier gap-only disposition is historical context only. Do not use it to defer any software, simulator, mock, firmware, EDA/modeling, documentation, CI, packaging, or integration requirement. The authoritative full-scope section-to-Issue mapping is [maintainer-supplied-product-proposal-coverage-map.md](maintainer-supplied-product-proposal-coverage-map.md) and Issue #910.

# Helmet proposal — execution decision

- **Decision status:** execution baseline recorded for maintainer review
- **Reviewed:** 2026-12-20
- **Source basis:** maintainer-supplied product proposal reviewed on 2026-12-20; source repository identity, path, and URL are intentionally not recorded in this repository.
- **Target baseline:** `main` at `fff8f1520d24f8790f02751b14091dfadba7a440`
- **Canonical target specification:** [docs/spec/ENGINEERING.md](../spec/ENGINEERING.md)
- **Canonical task graph:** [docs/plan/plan.yaml](plan.yaml)
- **Decision tracker:** [#886](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/886)
- **Supplemental simulation epic:** [#887](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/887)

## 1. Executive decision

The 14-stage proposal is used as an input to product planning, **not as a literal backlog import**. Its original repository audit predates substantial implementation in this repository. Every proposed capability must therefore be reconciled against the current specification, accepted or proposed ADRs, the canonical plan DAG, source code, tests, and live GitHub Issues before creating work.

The project remains a software-first, hardware-independent occupational monitoring aid. It is not, by this decision, a medical device, diagnostic instrument, certified functional-safety system, emergency-response guarantee, or worker-performance evaluation system.

The current system contract has twelve logical components: processing core, HAL/sensor contracts, telemetry protocol, MCU firmware, simulator, Python binding, evaluation, Gateway, Dashboard, HIL, engineering tools/CI, and documentation/evidence. The proposal's additional applications, transport families, positioning stack, generic observability infrastructure, and reference PCB program are not automatically new product requirements.

**Only three new implementation gaps pass the Issue-creation test in this review:**

1. [#888 — deterministic raw signal-level PPG/IMU scenarios](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/888).
2. [#889 — profile-driven BME280 environmental simulation](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/889).
3. [#890 — sensor and channel behavior in Renode system simulation](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/890).

They are coordinated by [Epic #887](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/887). The decision record itself is tracked by #886.

## 2. Source and authority

The review used the proposal at the exact blob revision above and compared it with:

- [Software Engineering Specification](../spec/ENGINEERING.md), including the twelve-component system model, signal requirements, simulator contract, and verification tiers.
- [Engineering Contract](../spec/ENGINEERING-CONTRACT.md) and [Agent Orchestration](../spec/AGENT-ORCHESTRATION.md).
- [ADR 0028 — universal hardware platform and fleet operations](../adr/0028-universal-hardware-platform-and-fleet-operations.md).
- [ADR 0029 — device integration, optional transports, power safety, and signal processing](../adr/0029-device-integration-and-signal-processing.md).
- [ADR 0030 — universal sensor-driver ecosystem](../adr/0030-universal-sensor-driver-ecosystem.md) and the [sensor ecosystem roadmap](../hardware/sensor-ecosystem-roadmap.md).
- [Requirements](../requirements/requirements.yaml), [hazards](../safety/hazards.yaml), and the current [plan DAG](plan.yaml).
- Current source and tests under `sim/`, `firmware/renode/`, `crates/helmet-core/`, `crates/helmet-hal/`, `gateway/`, and `dashboard/`, plus the referenced GitHub Issues and merged PRs.

Authority follows the target repository's existing order: accepted evidence-backed ADRs, canonical engineering specification, engineering contract, then implementation details. The current GitHub state wins over dated status snapshots.

## 3. Section-by-section disposition of the proposal

### 3.1 Proposal sections 1–3 — executive summary, principles, and repository audit

**Decision: retain the intent; replace the proposal's historical gap list with current repository evidence.**

The no-hardware development invariant is preserved. Host fixtures, simulator runs, static checks, and Renode results are software evidence only. They are not substitutes for physical assembly, calibrated HIL, physiological validation, ethics approval, or regulatory assessment.

The proposal's original gap inventory is stale in several areas: signal-processing implementation, firmware/BSP, transport adapters, onboarding, device profiles, Gateway/Central, Responder, and product packaging have since received substantial work. Do not reopen those areas solely because the proposal listed them as missing.

### 3.2 Proposal section 4 — cross-cutting engineering foundations

| Proposal area | Current disposition | Execution decision |
|---|---|---|
| 4.1 Architecture engineering | The core/HAL/protocol/Gateway/Dashboard boundaries and hardware-neutral profiles are defined in the canonical specification and ADRs 0028–0030. | Retain existing architecture. No duplicate architecture epic. Deviations require an ADR. |
| 4.2 Requirements and traceability | Stable requirement IDs, hazards, plan graph, trace tooling, and work-package registration already exist. #800 and #807 cover the unified specification and work-package register. | Keep these canonical registries current; no second requirements database. |
| 4.3 Data and API evolution | Protocol and Rust/Python codec work (#68/#69), trace package/replay (#391), Gateway ingestion (#802), and Dashboard cursor replay (#804) already cover the principal contracts. | Extend existing versioned contracts only when a specific compatibility gap is proven. |
| 4.4 Security engineering | Protocol security, device identity/key lifecycle (#619), signed update lifecycle (#620), tenant isolation (#763), and driver trust/downgrade checks (#768) are already addressed in software. | Preserve fail-closed, least-privilege and version-pinned controls. No generic duplicate security epic. |
| 4.5 Privacy engineering | Privacy/data-rights decisions (#73/#570), synthetic-only local data lifecycle (#603), and local non-human trace import (#740) define the current software boundary. | Keep human-data activity gated by #83 and its real external prerequisites. No human-data ingestion in the simulator work. |
| 4.6 Reliability engineering | Offline delivery, bounded outbox (#544), simulator/HIL recovery (#491), power-fail software preparation (#529), and related resilience work are already tracked or merged. | Add only reproducible defects or missing failure contracts; do not create an unbounded “reliability completion” Issue. |
| 4.7 Observability | Dashboard live traces/telemetry (#597/#804) and diagnostics (#598) exist. | Continue exposing explicit stale, fault, sequence, and provenance state. A Prometheus/Grafana stack is not a current product requirement. |
| 4.8 Testing strategy | The project already has deterministic fixtures, independent event ground truth (#258), implementation verification (#64), profile simulation (#594), and Renode boot checks (#70/#325). | Close the specific sensor-signal and system-simulation gaps in #888–#890. Keep tests seeded and exact-head. |
| 4.9 CI/CD and release | Tiered CI and the OCI pull-and-run product delivery (#769) are implemented. The M5 release/evidence workflow remains in the existing plan (#85). | Reuse the current workflow and release contracts. Do not create a second release pipeline or equate an OCI image with a GitHub Release. |
| 4.10 Documentation | README and architecture reconciliation (#738/#800), sensor roadmap, ADRs, and plan docs exist. | This decision record is added under #886; update canonical docs with implementation, not parallel status snapshots. |
| 4.11 Accessibility and localization | Dashboard keyboard, screen-reader, Persian RTL, and locale support were delivered by #628. | Preserve these semantics in future UI changes; no duplicate accessibility epic. |
| 4.12 Design system | The proposal suggests a design system, but the canonical system contract does not define a separate design-system product or a missing component that warrants an independent Issue. | Defer until a concrete cross-screen inconsistency or product requirement is demonstrated. |
| 4.13 Risk management / FMEA | The hazard register and requirement links already exist; safety and alert behavior are bounded by the canonical specification and ADRs. | Update hazards alongside real design changes. Do not invent thresholds or claim standards compliance. |
| 4.14 Maintainability and code quality | Typed contracts, deterministic core constraints, formatting/linting, dependency/license checks, and CI gates are established. | Preserve existing quality gates; create defect Issues from observed failures only. |
| 4.15 Data governance and lifecycle | Versioned trace packages, local retention/deletion controls (#603), privacy policy (#73), and human-data prerequisites (#83) exist. | Keep source data local, synthetic or explicitly non-human. Never add raw human records to Git, Actions, logs, or Releases. |
| 4.16 Concurrency and ordering | Monotonic sample time, sequence semantics, bounded outbox, and cursor replay are already represented in core/protocol/Gateway work. | The new simulator tasks verify these behaviors under deterministic disturbances; they do not redefine the protocol. |
| 4.17 Scalability and multi-tenancy | Central tenant/site isolation (#803) and profile/driver isolation work (#763) are implemented. | Do not add a generic scale-out platform without an observed capacity or isolation gap. |
| 4.18 Standards integration | ADRs and the sensor roadmap cite primary specifications and datasheets, but references do not establish certification or regulatory compliance. | Pin exact revisions when implementing a concrete part/protocol. Standards assessment remains a separate qualified-human activity where required. |
| 4.19 Device lifecycle management | Device identity (#619), signed firmware update/rollback (#620), profile-specific builds (#621), and fleet/profile work (#580) already cover core software lifecycle functions. | Extend exact supported profiles; do not promise universal plug-and-play or runtime driver loading. |

### 3.3 Proposal section 5 — UX foundations

| UX topic | Current disposition |
|---|---|
| Personas, user journeys, and task analysis | Useful product discovery methods, but the proposal does not supply an approved, distinct user-facing requirement that justifies a new engineering blocker. |
| Progressive disclosure, error prevention, and recovery | The Dashboard profile builder (#584), diagnostics (#598), and integration with the native resolver/catalog (#742) already implement the current operator-facing software path. |
| Empty states and onboarding | Covered by the profile/onboarding workflow (#584) and related Dashboard work. |
| Usability testing | Continue with concrete UI acceptance tests when a user journey changes. Do not create a generic test program without a defined target workflow. |
| Accessibility and localization | Already addressed by #628; preserve keyboard, screen-reader, locale, and RTL behavior. |

**Decision:** no new UX-wide Issue. Do not mistake the operator-facing Dashboard or the Responder application for a separate wearer mobile application.

### 3.4 Proposal section 6 — unified development stages

| Stage | Proposal content | Current decision and tracking |
|---:|---|---|
| 0 | Contract audit and status-of-truth consolidation | Canonical specification, ADRs, requirements, hazards, plan DAG, #800, and #807 already provide the sources of truth. This review is recorded by #886. No second status registry. |
| 1 | Physiological and environmental simulator | **Partial gap.** Existing raw-count fixtures (#61), profile-driven virtual hardware (#594), signal algorithms (#622–#626/#711), and BME280 driver (#796) exist. New #888 adds raw signal-level PPG/IMU scenarios; #889 adds a BME280-only environmental fixture; #890 adds system-level Renode sensor/channel coverage. GNSS/position is deferred. |
| 2 | Transport abstraction and automatic BLE/Wi-Fi/LTE/LoRa selection | The common protocol/link boundary and optional BLE/conditional IrDA implementations (#68, #614, #615) already exist. The product does not currently require every listed radio or a universal automatic fallback chain. The Setup Wizard already has profile/onboarding work (#584). No new generic transport/auto-selection Issue. |
| 3 | Signal-processing core (HR/SpO₂/fall) | Software processing, quality, HR, SpO₂, fusion, and candidate event detection are already covered by #622–#626 and #711. New simulator scenarios supply repeatable raw test inputs; they do not reimplement algorithms or validate physiological accuracy. |
| 4 | Firmware BSPs and ready-made MCU examples | Second-vendor compile-only BSP work (#613), firmware/Renode boot (#70), profile-specific builds (#621), signed updates (#620), and conditional transports already exist. No promise of BSP coverage for every board. Physical support remains profile-specific and unverified until accepted under the existing M4 process. |
| 5 | Multi-technology positioning | GNSS, UWB, Wi-Fi positioning, fusion, and automatic selection are not required by the canonical system contract or an accepted product ADR. No Issue is created. Revisit only after a concrete positioning requirement and sourced trade-off exist. |
| 6 | Mock adapters, ready-made profiles, and resolver | Universal profile/driver/fleet work (#580), onboarding (#584), catalog (#585/#586), virtual hardware (#594), Dashboard resolver integration (#669/#742), and the universal sensor roadmap (#794) already cover the software architecture. Compatibility remains an exact profile/device/driver/BSP/toolchain/evidence tuple, not a Cartesian-product guarantee. |
| 7 | Gateway and Central end-to-end completion | Gateway synthetic ingestion (#802), Central/tenant/site service (#803), Dashboard live telemetry/replay (#804), alert routing (#805), and Responder PWA (#806) have been implemented and closed. No duplicate end-to-end epic. |
| 8 | Low-latency live display optimization | Live telemetry and trace inspection exist (#597/#804). The proposal's <500 ms target and the specification's proposed latency values are not approved acceptance thresholds. No numeric SLO or performance Issue is created without a decision, measurement plan, and evidence. |
| 9 | Simplified Dashboard and stakeholder UX | Profile onboarding (#584), live views and trace/diagnostics (#597/#598), accessibility/localization (#628), local trace import (#740), and catalog/resolver integration (#742) cover the current Dashboard scope. No generic redesign Issue. |
| 10 | Separate worker/wearer mobile application | This is distinct from the existing Responder PWA (#806). The canonical architecture does not currently approve a separate Worker App, BLE pairing/mobile health UI, or manual SOS product. Defer; no Issue. A future app requires a separate product/security/privacy decision and user journeys. |
| 11 | Reliability, security, and observability completion | The concrete parts are covered by #491/#494/#528/#529/#544, #597/#598/#603, #619/#620, #763/#768, and #802–#805. Generic SLO/error-budget, circuit-breaker, and distributed-tracing expansions are not added without a specific failure/capacity requirement. |
| 12 | Hardware connection without redevelopment | The universal hardware platform and driver ecosystem (#580/#794; ADRs 0028–0030) support staged expansion through explicit profile and evidence levels. They do not promise automatic detection or guaranteed no-redevelopment compatibility for arbitrary devices. Physical acceptance remains under #80/#195/#196/#81. |
| 13 | Reference circuit designs and behavioral modeling | No exact production BOM, board, electrical topology, optical stack, or approved reference circuit is selected. Software cannot validate a physical circuit. Do not create generic PCB/schematic work or imply circuit simulation satisfies HIL. |
| 14 | Documentation, research tooling, and packaging | Documentation and software evidence tooling already exist; OCI delivery is covered by #769. Scientific/human-data execution and publication remain within the separate M5 plan (#82–#88). No new publication or dataset work is inferred from this proposal. |

## 4. New executable work packages

### #888 — deterministic raw signal-level PPG/IMU scenarios

**Purpose:** supply deterministic, synthetic raw optical and inertial samples that exercise the existing HAL and processing paths beyond opaque random counts.

**Included:** seeded baseline and bounded variation; motion-correlated optical artifact; baseline offset/drift; saturation; missing/contact-loss; stale and transport/device fault scenarios; fixed-seed replay; separation of scenario truth from detector output.

**Excluded:** human data, copied public datasets, clinical/physiological waveforms or claims, HR/SpO₂/fall outputs, thresholds, sample-rate claims, optical geometry, mounting, calibration, or hardware noise claims.

**Dependencies:** #60, #61, #78, #594. Paths: `sim/signals/` and `tests/test_signal_simulation.py`.

### #889 — profile-driven BME280 environmental simulation

**Purpose:** exercise the existing BME280 driver and raw environmental contract using deterministic profile-derived synthetic fixtures.

**Included:** the BME280 temperature/pressure/humidity subset; version-pinned register/calibration layout; explicit timestamps, sequence, status, and calibration provenance; bounded missing/stale/invalid/timeout/transport/recovery scenarios; explicit simulator evidence.

**Excluded:** generic gas/air-quality/particulate/sound models, derived altitude/weather/heat-stress, human/live environmental data, physical accuracy, target-board proof, or HIL.

**Dependencies:** #60, #78, #594, #796. Paths: `sim/environment/`, `sim/devices/`, `sim/profiles/`, and `tests/test_environment_simulation.py`.

### #890 — Renode sensor/channel system simulation

**Purpose:** extend the pinned Renode boot regression with deterministic modeled sensor/peripheral and communication-channel behavior.

**Included:** a version-pinned model path; exact firmware/model/scenario provenance; normal and faulted sensor interactions; supported loss/corruption/duplicate/reorder/link-cut cases; explicit fault/recovery checks; local-alert independence; existing boot/vector checks retained.

**Excluded:** physical sensors or boards, optical/IR range, EMI, electrical/power/battery behavior, calibration, physiology, medical/clinical/safety claims, or HIL.

**Dependencies:** #70, #78, #888. BME280 host simulation #889 is intentionally **not** a Renode prerequisite until an exact BME280 firmware target path is verified. Paths: `firmware/renode/`, `tests/test_firmware_boots_in_renode.py`, and `tests/test_renode_sensor_channel_simulation.py`.

## 5. Execution order and integration rules

1. #888 and #889 may proceed independently after their listed prerequisites; their new module/test paths are separate.
2. #890 follows #888 and the existing Renode firmware baseline. It does not depend on #889.
3. Each task uses a short-lived Issue branch named `<type>/issue-<number>-<slug>`, starts from latest `main`, and produces a reviewable Draft PR. Do not use `agent/*`, push directly to `main`, or create speculative branches.
4. Reconcile each PR with current `main`, run the relevant local tests, and require exact-head CI plus the repository's authorized merge gate. A planned test or a stale run is not passing evidence.
5. The canonical plan DAG owns dependencies and path ordering. Shared paths are changed only after the existing path owner dependency is satisfied.
6. No child task is a dependency of physical M4 gate #81 or scientific M5 gates #82–#88.

## 6. Evidence and release boundaries

The following states are different and must remain different:

- DOCUMENTED
- IMPLEMENTED
- HOST_CONFORMANT
- CI_VERIFIED
- RENODE_SIMULATED
- TARGET_BUILD_VERIFIED
- PHYSICAL_HIL_ACCEPTED
- SCIENTIFICALLY_VALIDATED

A simulator or Renode pass can support software implementation verification only. It cannot prove sensor accuracy, real-world physiological behavior, physical link range, EMC/EMI immunity, power runtime, mechanical fit, safety, clinical validity, certification, or production readiness.

Human/worker data, confirmatory experiments, and scientific publication remain subject to the existing M5 gates and external ethics, consent, data-rights, privacy/legal, preregistration, and reference-instrument prerequisites. A pending external prerequisite blocks only the activity it governs; it does not prevent independent software development.

All numerical targets quoted in the proposal—including latency, sampling, resources, power, and physiology—remain non-binding unless selected through the existing evidence-backed decision process and verified by an appropriate test.

## 7. Explicitly deferred or excluded proposals

The following are deliberately not new active engineering Issues in this decision:

- A standalone Worker App/mobile health application.
- GNSS/UWB/Wi-Fi multi-technology positioning and automatic positioning fusion.
- Universal Wi-Fi/LTE/LoRa transport implementations or an automatic transport fallback policy.
- A generic Prometheus/Grafana, distributed tracing, SLO/error-budget, or chaos platform absent an accepted operational requirement.
- A design-system project or generic UX/persona research program without a concrete approved user workflow.
- Generic reference PCB/schematic design, physical assembly, or unselected BOM work.
- Universal plug-and-play compatibility across arbitrary sensors and boards.
- Dataset ingestion, human-data experiments, physiological accuracy claims, or paper/publication outputs outside the existing M5 approvals.

These are scope decisions, not claims that such work is technically impossible. A future proposal must first establish a concrete product requirement, source-backed alternatives, privacy/safety implications, exact ownership, and an independent acceptance outcome.

## 8. Reference baseline
- Target baseline: [main commit `fff8f152`](https://github.com/mojtaba-arvin/health-monitoring-helmet/commit/fff8f1520d24f8790f02751b14091dfadba7a440).
- Canonical spec: [ENGINEERING.md](../spec/ENGINEERING.md), blob `6efb104557608fcd3f107e0d9d40f16913080fd7`.
- Canonical DAG: [plan.yaml](plan.yaml), baseline blob `e84df0d4a0a5d6cb685e64509e6ccfcdb7a0c22d`.
- Product/hardware decisions: [ADR 0028](../adr/0028-universal-hardware-platform-and-fleet-operations.md), [ADR 0029](../adr/0029-device-integration-and-signal-processing.md), [ADR 0030](../adr/0030-universal-sensor-driver-ecosystem.md).
- Hardware ecosystem roadmap: [sensor-ecosystem-roadmap.md](../hardware/sensor-ecosystem-roadmap.md).
- Renode runner uses pinned Renode 1.17.1 and checksum verification; its existing script currently checks firmware startup/vector/boot counter rather than modeled sensor/channel behavior.
- BME280 part-level implementation is constrained by the exact Bosch datasheet revision recorded in #796 and ADR 0030. That source establishes a driver contract, not the physical performance of a complete helmet/module assembly.
