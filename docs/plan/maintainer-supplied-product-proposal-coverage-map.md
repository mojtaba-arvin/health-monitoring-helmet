# Full-scope product proposal coverage map

**Status:** Full-scope baseline for the complete product roadmap.  
**Parent:** Issue #910.  
**Authority:** The full-scope direction recorded in Issue #893 and the canonical engineering/task graph.  
**Privacy:** Private source identity, location, and revision metadata are intentionally omitted. Public labels below are normalized repository terms, not a disclosure of private source paths or hashes.

> **Supersession:** This map replaces the earlier gap-only disposition in [helmet-doc-execution-decision.md](helmet-doc-execution-decision.md). That earlier document must not be used to defer a software, simulator, mock, firmware, EDA/modeling, documentation, CI, packaging, or integration requirement solely because physical hardware is unavailable.

The source numbering is preserved. The 12 top-level product sections are normalized to the twelve logical system components in the canonical engineering specification. Foundation numbering follows the source-specific task identifiers and titles (for example, Issue #1009 explicitly covers section 4.3); it is not inferred from the unnumbered scope-bullet order in the foundation epic.

## 1. Twelve top-level product sections

| Section | Normalized heading | Existing delivery Issues |
|---|---|---|
| 1 | Processing core | #57, #59, #62, #69, #711, #888, #921, #1033 |
| 2 | HAL and sensor contracts | #60, #78, #80, #195, #196, #943, #944, #1031 |
| 3 | Telemetry protocol | #68, #69, #917, #918, #919, #946, #947, #1015, #1030 |
| 4 | MCU firmware | #70, #890, #922, #923, #924, #925, #926, #927, #928, #929, #930, #931, #932, #933, #934, #935, #1031, #1046 |
| 5 | Simulator | #61, #888, #889, #890, #914, #915, #916, #1030, #1044, #1045 |
| 6 | Python bindings | #62, #69, #669 |
| 7 | Evaluation and experiments | #63, #64, #83, #84, #86, #87, #88, #921, #1003, #1004, #1011, #1012, #1015 |
| 8 | Gateway | #74, #544, #547, #583, #586, #596, #598, #599, #600, #601, #602, #603, #619, #620, #802, #946, #947, #948, #950, #972, #973, #976, #1010, #1025, #1026, #1047 |
| 9 | Dashboard | #584, #597, #598, #628, #669, #904, #920, #942, #945, #956, #957, #958, #959, #960, #961, #962, #963, #964, #1020, #1021, #1026, #1032 |
| 10 | Hardware-in-the-loop | #80, #81, #195, #196, #491, #494, #890, #1022 |
| 11 | Engineering tools and CI | #43, #44, #45, #46, #49, #53, #634, #1015, #1023, #1042, #1048 |
| 12 | Documentation and evidence | #85, #87, #909, #910, #911, #912, #1001, #1002, #1003, #1004, #1005, #1006, #1007, #1008, #1011, #1012, #1015, #1022, #1023, #1024, #1026, #1027, #1028, #1029, #1030, #1031, #1047 |

## 2. Fourteen delivery stages

Stage 0 is a prerequisite pre-stage and is not counted among the fourteen delivery stages.

| Stage | Scope | Epic | Requirement / child Issues |
|---:|---|---:|---|
| 1 | Physiologic and environmental simulator | #887 | #888, #889, #890, #914, #915, #916, #1044, #1045 |
| 2 | Transport abstraction and auto-selection | #897 | #917, #918, #919, #920, #1030 |
| 3 | Complete signal-processing pipelines | #898 | #921, #1033 |
| 4 | MCU BSP targets and firmware examples | #899 | #922, #923, #924, #925, #926, #927, #928, #929, #930, #931, #932, #933, #934, #935 |
| 5 | Multi-technology location providers | #900 | #937, #938, #939, #940, #941, #942 |
| 6 | Mock adapters and ready-made profiles | #901 | #943, #944, #945 |
| 7 | Simulator-to-Gateway-Central-Responder flow | #902 | #946, #947, #948, #949, #950 |
| 8 | Live telemetry and display latency | #903 | #951, #955 |
| 9 | Dashboard and stakeholder workflows | #904 | #956, #957, #958, #959, #960, #961, #962, #963, #964 |
| 10 | Worker helmet mobile application | #905 | #966, #971 |
| 11 | Reliability, security and observability | #906 | #972, #973, #974, #976, #977, #978, #979, #980, #981, #1009, #1013, #1025, #1034, #1040, #1041, #1042, #1048 |
| 12 | 2026 sensor catalog and no-redevelopment guarantee | #907 | #944 |
| 13 | Reference circuits and behavioral models | #908 | #80, #195, #196 |
| 14 | Documentation, research tools and packaging | #909 | #1001, #1002, #1003, #1004, #1005, #1006, #1007, #1008, #1024, #1047 |

## 3. Nineteen engineering foundations

| Source section | Normalized requirement | Delivery Issues |
|---|---|---|
| 4.1 | Architecture and bounded contexts | #911 |
| 4.2 | Stakeholder requirements, NFRs and executable traceability | #912 |
| 4.3 | REST API semantics, OpenAPI, compatibility, pagination, rate limits and idempotency | #1009 |
| 4.4 | Security, threat modeling, supply-chain provenance and secure boot | #974, #976, #1035, #1046, #1048 |
| 4.5 | Privacy, consent, data governance and research access boundaries | #83, #84, #1003, #1011, #1012 |
| 4.6 | Measurable SLOs and error-budget policy | #1034 |
| 4.7 | Operational metrics and dashboards | #973, #1013, #1040, #1041 |
| 4.8 | Cross-service contract compatibility and golden-vector verification | #1015, #921, #943 |
| 4.9 | Semantic versioning and API deprecation policy | #1018 |
| 4.10 | CI/CD, controlled staging promotion and security analysis | #1042, #1048 |
| 4.11 | Accessibility, localization and RTL across user applications | #1020 |
| 4.12 | Shared design tokens, components and component documentation | #1021 |
| 4.13 | System FMEA, fail-safe analysis and safety traceability | #1022 |
| 4.14 | Maintainability, code quality and technical-debt controls | #1023 |
| 4.15 | Dataset catalog, data lineage and tamper-evident audit | #1024, #1047 |
| 4.16 | Clock synchronization, drift handling and event watermarks | #1025 |
| 4.17 | Multi-tenancy, capacity planning and storage partitioning | #1026 |
| 4.18 | Standards and interoperability adapters | #1027, #1028, #1029, #1030 |
| 4.19 | Provisioned, active, suspended and retired device lifecycle | #1031 |

## 4. Seven UX foundation sections

| Source section | Normalized requirement | Delivery Issues |
|---|---|---|
| 5.1 | Stakeholder personas and permissions | #961 |
| 5.2 | Stakeholder journeys and failure paths | #962 |
| 5.3 | Critical tasks and onboarding failure analysis | #963 |
| 5.4 | Reproducible usability-study metrics and sessions | #964, #1037 |
| 5.5 | Progressive disclosure by stakeholder role | #1032 |
| 5.6 | Validation, recovery, undo and critical confirmation | #960 |
| 5.7 | Guided onboarding tours and page-specific empty states | #959 |

Parent UX epic: #895. The mapped child Issues cover personas, journeys, task analysis, usability tooling and sessions, progressive disclosure, recovery/undo, and onboarding/empty states.

## 5. Additional foundation requirements outside the M4 task fragment

| Source section | Requirement | Delivery Issue |
|---|---|---|
| 4.5 | Versioned, revocable purpose/scope consent framework | #1011 |
| 4.5 | Managed encryption-at-rest and key rotation boundaries | #1012 |
| 4.8 | Cross-service contract compatibility and golden-vector verification | #1015 |
| 4.18 | Optional version-pinned LoRaWAN network profile and mock adapter | #1030 |

## 6. Requirement-level M4 task inventory

The machine-readable companion `maintainer-supplied-product-proposal-coverage-map.json` contains every task row from `docs/plan/tasks/m4-requirements.json`, with its Issue number, task identifier, title, live Issue state, plan status, execution readiness, and dependencies. This prevents a stage or foundation epic from hiding an unmapped child requirement.

- PPG red/infrared waveform and IMU motion/fall trajectories: #1044, #1045.

Issues #951, #1044, and #1045 were reopened after their earlier PRs merged because the canonical task graph still classifies the full acceptance as agent-executable and unverified. Their earlier merged changes remain; follow-up implementation is still required.
- GNSS and environmental event simulation, then reproducible profiles: #914, #915, #916.
- Transport provider, selection, failover and diagnostics: #917–#920.
- Complete signal pipeline validation: #921.
- Dual-layer fall candidate/confirmation contract: #1033 (verified in PR #1267).
- Location contract, UWB, BLE/Wi-Fi, indoor/outdoor selection, fusion and uncertainty: #937–#942.
- Typed mock bindings, component catalog and simulation activation: #943–#945.
- Authenticated simulator-to-Gateway flow, event engine, outbox, responder offline behavior and end-to-end acceptance: #946–#950.
- Latency/SLO measurement and reproducible load validation: #951, #955.
- Setup wizard, operator monitoring/debug, onboarding, recovery, personas, journeys, task analysis and usability: #956–#964.
- Worker app pairing and software-only verification: #966, #971.
- Reliability, observability, security, SLOs, operational metrics, structured logs, on-call, staging CD and security analysis: #972–#981, #1009, #1013, #1025, #1034, #1040–#1042, #1048.
- Research/data import, dataset catalog, lineage and audit: #1002–#1004, #1024, #1047.
- Device lifecycle, standards adapters, design system, FMEA, code quality and accessibility: #1020–#1023, #1026–#1031.

## 7. Hardware and research boundaries

- Physical board bring-up, instrumented power/brownout, and conditional IrDA SIR acceptance remain explicitly tracked by #80, #195, #196, with M4 reconciliation in #81.
- These physical gates do not block software BSP contracts, deterministic simulations, host tests, firmware compilation, reference circuits, behavioral models, documentation, or reproducible local workflows.
- Research tooling, synthetic fixtures, dataset cataloging, provenance, and non-human test paths proceed independently. Actual human-data collection or confirmatory research remains subject to the applicable ethics, consent, data-rights, and signed/timestamped protocol prerequisites (#82–#88, #1003, #1004).
- No simulator, mock, software build, or diagram may be promoted to physical, clinical, regulatory, or field evidence.

## 8. Execution gate

The coverage map is the prerequisite for feature implementation. After acceptance, execute the mapped Issues in dependency order using normal PRs, exact-head CI, and evidence-backed merge gates. After each successful merge, close the linked Issue and delete the branch if no useful unique work remains. Do not leave a branch merely because its commit differs from main; do not delete useful unique work without first transferring it through a normal PR.


## 9. Verified delivery updates (2026-12-23)

- GLIBC exception retirement: Issue #1067, merged PR #1262, main SHA `08f079996f2111336a1d70424e5c6b0afdc688b2`.
- Prior task-registry reconciliation: Issue #1183, merged PR #1194, main SHA `49510c72c48e571a68611de8c7714295d07bce0e`.
- Stage 3 dual-layer fall confirmation: Issue #1033, merged PR #1267, main SHA `55e9d71a4511bfefe35011c37ddae9b49bedcb27`.
- Stage 7 Event Engine: Issue #947, merged PR #1270, main SHA `3bfcb19285ee8092b744b0c62e6b27fa8205fd7f`.
- Stage 7 durable outbox package: Issue #948, merged PR #1271, main SHA `59492a65784ffcae68646ae4f8aa1f2e0b46443a`. Running-service integration and authenticated replay remain open in Issue #1274.
- 2026 sensor and transport catalog: Issue #944, merged PR #1281, main SHA `820aac8db50deec854a73ba7da2a3e75f1c10173`.
