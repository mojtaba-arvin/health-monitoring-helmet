# Verified task detail history

This file preserves the full descriptions, completion notes, and responsibility metadata for tasks whose lifecycle status is `verified`. The canonical task graph in `plan.yaml` keeps execution-critical fields compact; task IDs below remain the stable cross-reference.

## M0-BOOTSTRAP — Apply and read back repository bootstrap settings

- GitHub issue: #47

### Original description

Repository bootstrap settings (labels, milestones, squash-only/manual merge, auto-merge off, delete-branch-on-merge) were live-read and confirmed by the owner. Preserve the readback evidence in Issue #4; do not repeat account mutations unless drift is detected.

### Completion note

No completion note recorded.

---

## M0-CI — Implement ready-PR admission and bounded T1 slots

- GitHub issue: #45

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M0-CLOSEOUT — Close M0 after foundation controls and independent onboarding are evidenced

- GitHub issue: #51

### Original description

Close M0 after the repository foundation is reproducible, bootstrap settings are verified, and the one-time independent Blind Onboarding test has passed. CI budget enforcement, private backup/restore, peer code review, and acceptance reconciliation are not M0 exit gates.

### Completion note

No completion note recorded.

---

## M0-ENTRY — Open product-engineering entry gate after executable M0 controls pass

- GitHub issue: #50

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M0-EVIDENCE — Complete manifest, claims, and experiment provenance gates

- GitHub issue: #46

### Original description

Implement a versioned experiment manifest with non-empty output hashes, path allow-lists, and file/hash verification; append failed runs to evidence/index.jsonl; validate claims against indexed manifest hashes and code SHAs in main; generate docs/results only from manifests; label implementation-verification separately from physiological-validation; require preregistered and timestamped protocols for confirmatory research; software implementation verification requires protocol hash provenance but not a signature or external timestamp. Raw human data must never enter Git, Releases, or CI.

### Completion note

No completion note recorded.

---

## M0-MERGE — Implement serialized fail-closed merge gate

- GitHub issue: #44

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M0-ONBOARDING — Run independent clean-session Blind Onboarding

- GitHub issue: #48

### Original description

Execute docs/spec/ONBOARDING-TEST.md once in a genuinely fresh clean agent session with no history of the owner conversation. Authenticated read-only GitHub access is sufficient; local clone, shell, and local test execution are not prerequisites. Record exact main SHA, evaluator/session identity, answers, evidence links, and findings. This is a one-time blind-onboarding validation, not a PR code-review role. No independent peer review is used for future engineering changes; sensitive decisions require explicit evidence-backed decision in ChatGPT.

### Completion note

No completion note recorded.

---

## M0-PLAN — Build canonical M0-M5 plan and idempotent issue seeder

- GitHub issue: #43

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M0-PLAN-SEED-BOUNDED-EXECUTION — Bound plan-seeder GitHub CLI calls and workflow runtime; retry only safe operations.

- GitHub issue: #634
- Responsible actor: Repository agent or contributor

### Original description

Reliability hardening discovered while reconciling the 129-task plan; does not change task acceptance or physical/scientific gates.

### Completion note

Merged PR #635; rerun the canonical seeder with a fresh Gateway attempt and verify all reconciled issue/dependency state.

---

## M0-RECIPES — Wire the canonical just command entry points

- GitHub issue: #49

### Original description

Own the single justfile entry point for plan, next, slots, status, sweep, work, budget, experiment preflight, and existing repository checks. This task depends on all underlying commands so the recipes are executable when merged.

### Completion note

No completion note recorded.

---

## M1-ALERT-FSM — Implement the evidence-backed alert state machine and exhaustive transition tests

- GitHub issue: #59

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M1-ALERT-THRESHOLDS — Define non-numeric alert state semantics and keep physiological thresholds disabled

- GitHub issue: #58

### Original description

Define and test non-numeric INFO/WARNING/DANGER/FAULT state semantics, fault precedence, latching, and acknowledgement. All numeric HR, SpO2, fall, and sensor-fault thresholds remain UNSET and disabled. No operational alert is enabled by this task. Numeric threshold selection and activation require a documented ADR, target-population rationale, reference measurements, hazard analysis, validation evidence, tests, and exact-head CI.

### Completion note

No completion note recorded.

---

## M1-ALGORITHM-DECISIONS — Research and document physiological algorithm acceptance boundaries

- GitHub issue: #56

### Original description

Use authoritative sources and comparative evidence to document the conservative M1 HR/SpO2/motion scope, participant-wise evaluation, uncertainty, and explicit limits. No owner yes/no is required; numeric thresholds, physiological claims, and participant research remain gated by validation evidence and external prerequisites.

### Completion note

No completion note recorded.

---

## M1-APPROVAL — Remove mechanical owner-attestation gates and preserve evidence-based governance

- GitHub issue: #53

### Original description

Remove mechanical owner yes/no, delegated-attestation, human-gate-label, and blocked-human blockers from planning, orchestration, worker admission, and merge. Preserve exact-head CI, supervisor T0, dependency closure, ADRs, tests, and all external ethics, consent, data-rights, legal, procurement, physical-safety, and scientific-evidence prerequisites.

### Completion note

No completion note recorded.

---

## M1-CORE — Implement algorithm-agnostic deterministic no_std core primitives and typed fault/time contracts

- GitHub issue: #57

### Original description

T1 deterministic software-contract work. Require exact-head T1 CI, supervisor T0, Rust contract/property tests, and ordinary schema-v1 CI provenance; do not require a schema-v2 T4 experiment manifest.

### Completion note

No completion note recorded.

---

## M1-DATASETS — Research dataset versions, hashes, licences, and redistribution rights

- GitHub issue: #54

### Original description

For PPG-DaLiA, WESAD, BIDMC, SisFall, and UP-Fall, record exact release/version, official landing page, licence, SHA-256, redistribution permission, and access date in evidence/datasets/registry.yaml and ADR 0005. Mark unverifiable facts UNVERIFIED.

### Completion note

No completion note recorded.

---

## M1-EDGE-RESEARCH-SKILL — Create reusable helmet edge-systems research skill

- GitHub issue: #257

### Original description

Codify repository-specific edge-systems research, failure analysis, evidence quality, privacy boundaries, and conversion of findings into implementation/test plans.

### Completion note

No completion note recorded.

---

## M1-ENTRY — Open M1 core and simulator work

- GitHub issue: #52

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M1-EVAL — Run the evidence-governed implementation-verification evaluation

- GitHub issue: #64

### Original description

Run only the registered deterministic software verification command `just check` on the exact main SHA through the dedicated manual workflow. Produce a schema-v2 manifest, exact test inventory and pass/fail totals, toolchain/lockfile provenance, deterministic replay/fault-injection results, evaluation report, and claims-gate validation. No cryptographic signature, external timestamp, owner attestation, datasets, human data, physical hardware, or scientific/physiological/clinical/safety/medical claims are in scope. Failed and incomplete runs remain indexed.

### Completion note

No completion note recorded.

---

## M1-EVAL-GUARD — Prepare fail-closed T4 evaluation workflow and empty registry

- GitHub issue: #255

### Original description

Prepare a dedicated manual T4 preflight workflow and empty experiment registry. This is T1 preparation only; no experiment is run or evidence created.

### Completion note

No completion note recorded.

---

## M1-EVAL-RUNTIME-FIX — Repair the M1 verification runner's container Git metadata and shell contract

- GitHub issue: #269

### Original description

Repair the exact container checkout's Git trust/index visibility and explicitly use Bash for PIPESTATUS capture. This is runner correctness, not evaluation evidence; M1-EVAL remains blocked until this issue is merged and a fresh exact-main evaluation succeeds.

### Completion note

No completion note recorded.

---

## M1-GATE — Accept M1 core and simulator milestone

- GitHub issue: #65

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M1-HAL — Implement typed HAL ports and simulator conformance backend

- GitHub issue: #60

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M1-ISSUE-SEEDER-HARDENING — Harden plan seeder against Issue title and body regressions

- GitHub issue: #435

### Original description

Make plan seeding deterministic and non-destructive: validate explicit Conventional Issue titles, preserve existing epic/task history and manual sections, and keep the live plan-to-Issue mapping stable on every re-seed.

### Completion note

No completion note recorded.

---

## M1-METRICS — Implement implementation-verification metrics and non-accuracy guardrails

- GitHub issue: #129

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M1-PHASE-INDEPENDENT-INFRA — Enable phase-independent evidence infrastructure with runtime gates

- GitHub issue: #174

### Original description

Permit narrowly scoped T1 infrastructure to be implemented before a later milestone entry only when the exact runtime gate is declared and enforced. M5-RELEASE-WORKFLOW may be built early but must refuse publication until M5-ENTRY is accepted; physiological/confirmatory publication additionally requires M5-ETHICS and M5-PREREG.

### Completion note

No completion note recorded.

---

## M1-PLAN-ISSUE-RECONCILIATION — Reconcile active plan tasks, GitHub Issues, native dependencies, and status surfaces

- GitHub issue: #271

### Original description

Keep the task DAG and GitHub Issues bijective for active work, record explicit reasons for completed/internal tasks without dedicated Issues, and let the existing plan seeder reconcile native blockedBy edges. Remove frequently stale status duplication in favour of live GitHub Issues, PRs and Actions.

### Completion note

No completion note recorded.

---

## M1-PLAN-RECONCILIATION — Reconcile merged M1 research task completion provenance

- GitHub issue: #259

### Original description

Reconcile merged M1 research task status and completion provenance using exact-head CI evidence. Preserve the boundary that synthetic event infrastructure is software-only and supplies no detector-performance, physiological, clinical, safety, or hardware result.

### Completion note

No completion note recorded.

---

## M1-PROTOCOL — Prepare implementation-verification protocol and reconcile M1 status

- GitHub issue: #63

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M1-PY — Expose Rust core to Python through a dependency-free batch bridge and prove parity

- GitHub issue: #62

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M1-SENSOR — Select sensor component candidates and define the raw sensor contract for the next design stage

- GitHub issue: #55

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M1-SIM — Implement deterministic simulator and fault injection

- GitHub issue: #61

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M1-SYNTHETIC-PIPELINE — Build independent synthetic event and detection ground-truth pipeline

- GitHub issue: #258

### Original description

Create versioned, seeded software-only scenarios and independently generated ground truth; adapt an explicitly registered detector to per-event predictions; define event-level metric denominators, exclusions, uncertainty, and reproducibility provenance. Any synthetic detector used to exercise the harness must be explicitly identified as test-only and cannot represent a production, physiological, or confirmed-fall detector.

### Completion note

No completion note recorded.

---

## M1-WORKER-EXECUTION — Resume sustained worker execution policy after M1 acceptance

- GitHub issue: #140

### Original description

Paused work from closed stale Draft PR #141. Preserve its branch for diff salvage; do not resume until M1-GATE passes and the current-main diff is re-scoped. The issue is intentionally not an active CI-cost task.

### Completion note

No completion note recorded.

---

## M2-ENTRY — Open M2 protocol and firmware work

- GitHub issue: #66

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M2-FIRMWARE — Implement Embassy firmware and Renode system verification

- GitHub issue: #70

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M2-GATE — Accept M2 protocol and firmware milestone

- GitHub issue: #71

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M2-GATE-AUTOMATION — Automate M2-GATE closure after accepted M2 evidence publication

- GitHub issue: #314

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M2-MCU — Research MCU/board options and verify Embassy/Renode support

- GitHub issue: #67

### Original description

Evaluate nRF52840 as the default candidate, not a physically verified selection. Verify official Nordic datasheet revision, Embassy support, Renode model availability and limitations, target/toolchain compatibility, power/peripheral evidence, and evidence-backed decision in ADR 0007.

### Completion note

No completion note recorded.

---

## M2-PROTO — Implement Rust/Python codecs and versioned golden vectors

- GitHub issue: #69

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M2-PROTO-DECISION — Specify protocol bytes, CRC, authentication, replay, and compatibility

- GitHub issue: #68

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M2-SENSOR-DEGRADATION — Research sensor degradation and trustworthy measurement-state semantics

- GitHub issue: #187

### Original description

Specify sensor failure modes, quality/freshness states, temporal semantics, recovery behavior, and simulator fault-injection consequences.

### Completion note

No completion note recorded.

---

## M3-DASHBOARD — Implement live dashboard, replay, stale and FAULT visibility

- GitHub issue: #75

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M3-E2E — Verify Renode-to-gateway-to-dashboard behaviour

- GitHub issue: #76

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M3-ENTRY — Open M3 gateway and dashboard work

- GitHub issue: #72

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M3-GATE — Accept M3 gateway and dashboard milestone

- GitHub issue: #77

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M3-GATEWAY — Implement local-first gateway persistence, API, and replay

- GitHub issue: #74

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M3-OFFLINE-DELIVERY — Research offline-first telemetry delivery and recovery guarantees

- GitHub issue: #188

### Original description

Define bounded store-and-forward, durable acknowledgement, deduplication, event-time semantics, overflow, and partition recovery.

### Completion note

No completion note recorded.

---

## M3-PRIVACY — Define evidence-based privacy, retention, access, and deletion policy

- GitHub issue: #73

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M4-ACQUISITION — Implement profile-driven multi-sensor acquisition and timebase orchestration.

- GitHub issue: #592
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Software acquisition orchestration merged in PR #686; exact-head T1 and authorized merge gate passed. Physical M4/HIL acceptance remains separate under Issue #81; no hardware acceptance is claimed.

---

## M4-ADR-0021-RECONCILE — Reconcile M3 offline delivery ADR status with the implemented local gateway boundary

- GitHub issue: #538

### Original description

Correct ADR 0021 and the coverage matrix to distinguish verified M3 local gateway behavior from unimplemented upstream store-and-forward, priority overflow, retry scheduling, and physical storage guarantees. Add regression tests so the full ADR is never overstated. The plan registry edit is administrative metadata; owned task artifacts are listed below.

### Completion note

No completion note recorded.

---

## M4-ADR-0028 — Record and validate the universal hardware platform and fleet-operations architecture decision.

- GitHub issue: #606
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Implement and test: record and validate the universal hardware platform and fleet-operations architecture decision..

---

## M4-ADR-0029 — Record the second-stage device integration, transport, power, signal-processing and evidence architecture.

- GitHub issue: #612
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #633; no second MCU is supported until #613 build proof passes.

---

## M4-AGENT-READINESS-RECONCILE — Reconcile agent readiness instructions with the current governance contract

- GitHub issue: #557

### Original description

Align docs/spec/AGENT-READINESS.md with AGENT-CONTRACT.md and skills/branch-lifecycle-governance/SKILL.md. Correct the stale agent/<issue>-<slug> branch instruction, routine STATUS.md update instruction, non-draft PR wording, and M0 closeout statement. Preserve the current no-numeric-branch-cap and public-repository decisions; do not reopen branch protection/Rulesets. Record the user's no-archive preference as a consumer customization: merge wanted work, repair incomplete wanted work to mergeable, and delete unused/superseded branches after exact-SHA, open-PR, and active-workflow checks; preserve required evidence in accepted repository artifacts, not archive refs/tags.

### Completion note

No completion note recorded.

---

## M4-ALERT-OUTPUTS — Implement safe local LED, buzzer and haptic output adapters.

- GitHub issue: #617
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #654; exact-head T1, Rust host tests, Python acceptance tests and documentation CI passed.

---

## M4-BLE-TRANSPORT — Implement the optional BLE transport adapter.

- GitHub issue: #614
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #698; exact-head T1 and required checks passed.

---

## M4-BUS-ABSTRACTIONS — Expand portable bus and peripheral capability interfaces.

- GitHub issue: #587
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed and merged in PR #640; this verifies software interfaces only and does not claim a physical BSP or HIL result.

---

## M4-CALIBRATION — Implement the versioned calibration artifact lifecycle and traceability.

- GitHub issue: #593
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed and merged in PR #681; physical M4 and M5 evidence remain separate.

---

## M4-CENTRAL-SERVICE — Implement self-hosted multi-site Gateway aggregation

- GitHub issue: #803
- Responsible actor: Repository agent/contributor with repository write access

### Original description

Self-hosted central service for multiple site Gateways. Use loopback transports and synthetic/non-human fixtures; no cloud, hosted broker, managed database, DNS, customer site or external provider is required. Do not enable raw human physiological payloads.

### Completion note

Software acceptance complete through merged PRs #827 and #828; physical M4 HIL and scientific M5 gates remain separate.

---

## M4-COMPATIBILITY-MATRIX — Publish an automated hardware compatibility and support maturity matrix.

- GitHub issue: #604
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed in merged PR #694 at 638918f4a42b571e20bb480fc76853cdc80879d3; exact-head CI, documentation CI, commit identity and authorized merge gate passed.

---

## M4-CONFIG-ROLLOUT — Implement versioned device configuration rollout and rollback.

- GitHub issue: #599
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Merged PR #730; exact-head T1 and Commit Identity checks passed.

---

## M4-CONTRIBUTOR-DOCS — Publish the user guide, contributor SDK and hardware integration documentation.

- GitHub issue: #605
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Profile onboarding documentation and example merged; remote multi-tenant onboarding and physical support remain separate product work.

---

## M4-COVERAGE-MATRIX-RECONCILE — Reconcile M4 software coverage rows with merged implementation and physical HIL boundaries

- GitHub issue: #541

### Original description

Update the M4 power-recovery and IrDA SIR coverage rows to reflect verified software implementations while retaining physical HIL blockers. Add regression tests for both status boundaries. Plan registry changes are administrative metadata; owned task artifacts are listed below.

### Completion note

No completion note recorded.

---

## M4-DASHBOARD-ACCESSIBILITY — Implement accessible and localized Dashboard workflows.

- GitHub issue: #628
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed and verified in PR #736.

---

## M4-DATA-LIFECYCLE — Implement privacy-aware retention, export, deletion and recovery.

- GitHub issue: #603
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Merged PR #729; exact-head T1 and Commit Identity checks passed.

---

## M4-DEVICE-INVENTORY — Implement multi-device inventory and enrollment.

- GitHub issue: #596
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed and verified in PR #719.

---

## M4-DEVICE-PROVISIONING — Implement per-device identity provisioning and key lifecycle.

- GitHub issue: #619
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #700; exact-head T1 and required checks passed.

---

## M4-DIAGNOSTICS — Implement device diagnostics and maintenance workflows.

- GitHub issue: #598
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Merged PR #726; exact-head T1 and Commit Identity checks passed.

---

## M4-DRIVER-CATALOG — Define driver catalog metadata and deterministic driver discovery.

- GitHub issue: #585
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed and merged in PR #645; the built-in production catalog intentionally remains empty until driver evidence is reviewed.

---

## M4-DRIVER-CONFORMANCE — Build a reusable automated driver conformance suite.

- GitHub issue: #595
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed and merged in PR #648; target adapter and HIL evidence remain separate profile-specific work.

---

## M4-DRIVER-TRUST — Implement trusted driver activation and package integrity policy.

- GitHub issue: #586
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Verified: PR #671 merged at b9ba65b9d89895359f8f806a4c4f96d2d7ccd4c8; exact-head T1 CI and authorized merge gate passed.

---

## M4-ENTRY — Open M4 hardware-ready work

- GitHub issue: #78

### Original description

No description recorded.

### Completion note

No completion note recorded.

---

## M4-ENV-BME280 — Implement the BME280 raw environmental driver over bounded I2C/SPI adapters and register exact host-tested catalog evidence.

- GitHub issue: #796
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580 and the universal sensor ecosystem. Host conformance is software evidence only; target build, simulator and physical HIL are independent evidence levels.

### Completion note

No further software work remains in this driver package; target-board build and physical HIL remain explicitly UNVERIFIED and separate.

---

## M4-FIRMWARE-MATRIX — Generate profile-specific firmware builds and immutable artifacts.

- GitHub issue: #621
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed and verified in PR #696.

---

## M4-FIRMWARE-UPDATE — Implement signed firmware update, anti-rollback and recovery lifecycle.

- GitHub issue: #620
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed and verified in PR #725.

---

## M4-FLEET-REPORTING — Implement operational fleet events, alerts and reporting.

- GitHub issue: #602
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Merged PR #731; exact-head T1 and Commit Identity checks passed.

---

## M4-GOVERNANCE-RECONCILE — Reconcile live milestone acceptance evidence and repository governance

- GitHub issue: #550

### Original description

Resolve the canonical gate-versus-checklist conflict with ADR 0024; align ENGINEERING.md, ACCEPTANCE.md and COVERAGE-MATRIX.md with live gate evidence and repository visibility/protection state; correct the M5-ETHICS ADR path collision; add regression tests. This is documentation/plan integrity work only and does not reopen M0, accept M4, enter M5, or change external gates.

### Completion note

No completion note recorded.

---

## M4-HARDWARE — Research and identify compatible physical board, sensors, and link components

- GitHub issue: #79

### Original description

Record a revision-pinned, reversible reference candidate comparison only. This research is informative input, not a hardware selection, BOM, whitelist, procurement authorization, or hard dependency for hardware-neutral software, architecture, simulator, profile-validation, or generic conformance work. Any compatible alternative or mixed-vendor profile remains admissible under docs/architecture/hardware-platforms.md.

### Completion note

No completion note recorded.

---

## M4-HARDWARE-NEUTRALITY-RECONCILE — Reconcile M4 hardware-neutral dependencies and acceptance

- GitHub issue: #564

### Original description

Correct the M4 task graph and supporting documentation so candidate hardware research is informative rather than a hard prerequisite for hardware-neutral software and profile-specific physical acceptance. Preserve the actual physical M4 gates. Remove ADR 0010/#79 as a hard dependency from generic controller research, simulator-backed HIL software, physical evidence schema, conditional power architecture, and physical profile-specific acceptance tasks. Keep physical acceptance dependent on shared software/evidence foundations and an identified reviewed profile/assembly. Clarify optional reference candidates, update Issue bodies, ADRs, HIL docs and coverage, and add regression tests.

### Completion note

No completion note recorded.

---

## M4-HIL-EVIDENCE — Define physical HIL evidence manifest and fail-closed validator

- GitHub issue: #494

### Original description

Define and validate the profile-neutral schema and fail-closed validator for future physical HIL evidence. The schema must support any compliant hardware profile and must not depend on candidate selection or physical hardware availability.

### Completion note

No completion note recorded.

---

## M4-HIL-SOFTWARE — Reconcile HIL preparation and harden simulator conformance coverage

- GitHub issue: #491

### Original description

Complete generic simulator-backed HIL conformance and recovery coverage against the vendor-neutral HAL ports. This is software-only and must remain independent of physical hardware selection, vendor/part numbers, and physical HIL.

### Completion note

No completion note recorded.

---

## M4-HR-ESTIMATOR — Implement a candidate heart-rate estimator with uncertainty.

- GitHub issue: #623
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #715; exact-head T1 and required checks passed.

---

## M4-HW-THREAT-MODEL — Threat-model configurable hardware, drivers and device lifecycle.

- GitHub issue: #607
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed by PR #709; exact-head T1 and required checks passed.

---

## M4-IDENTITY-AUDIT — Implement scoped multi-user identities, authorization and audit.

- GitHub issue: #600
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed in PR #688; exact-head CI and the authorized merge gate passed.

---

## M4-IMU-ALTERNATIVES — Implement BMI270 and LSM6DSOX as separate IMU alternatives.

- GitHub issue: #591
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Software implementation merged in PR #683; exact-head T1 and authorized merge gate passed. Physical M4/HIL acceptance remains separate under Issue #81.

---

## M4-IMU-FALL-CANDIDATE — Implement an IMU motion and fall-candidate detector.

- GitHub issue: #711
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #714; exact-head T1 and required checks passed.

---

## M4-IMU-ICM42686 — Implement the ICM-42686-P IMU driver.

- GitHub issue: #590
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Software driver implementation merged; physical ICM-42686-P qualification remains separate under M4 HIL.

---

## M4-INCIDENT-ROUTING — Route and escalate role-scoped operational safety incidents

- GitHub issue: #805
- Responsible actor: Repository agent/contributor

### Original description

Operational incident coordination only, not medical diagnosis or guaranteed emergency dispatch. Preserve local wearer warnings independently of the central service and external notification providers.

### Completion note

Incident routing and the provisioned same-site handoff extension completed in merged PRs #842 and #852; preserve subject-scoped authorization and recipient-bound notification delivery.

---

## M4-IRDA-APPLICABILITY-PREP — Define conditional IrDA SIR profile applicability

- GitHub issue: #575
- Responsible actor: Repository agent

### Original description

Repository-only preparatory work. Does not authorize external activity or claim external evidence.

### Completion note

Document the profile-scoped APPLICABLE/NOT_APPLICABLE/UNRESOLVED decision without assuming installed hardware.

---

## M4-IRDA-SIR-CONTROLLER — Assess IrDA SIR controller and signal compatibility

- GitHub issue: #256

### Original description

Research one conditional IrDA SIR controller execution path using public device specifications and the project-owned link contract. Treat nRF52840/TIMER/GPIOTE/PPI and TFBS4711 as reference candidates only; do not make them mandatory. This reusable architecture research does not depend on ADR 0010 candidate selection and does not select a physical link.

### Completion note

No completion note recorded.

---

## M4-IRDA-SIR-SOFTWARE — Implement deterministic software IrDA SIR pulse engine and bounded adapter

- GitHub issue: #528

### Original description

Implement the deterministic, bounded, hardware-independent SIR pulse engine and adapter behind a project-owned link contract. Use ADR 0011 only as one candidate execution model; do not bind the application contract to nRF52840, TFBS4711, or one physical controller.

### Completion note

No completion note recorded.

---

## M4-IRDA-TRANSPORT — Implement the conditional IrDA SIR hardware adapter.

- GitHub issue: #615
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #703; exact-head T1 and required checks passed.

---

## M4-LIVE-TELEMETRY-STREAMING — Stream live telemetry to authenticated operator clients

- GitHub issue: #804
- Responsible actor: Repository agent/contributor

### Original description

Live client streaming over the central service. Keep stale, simulated and unavailable states explicit; bound queues and isolate subscriptions by tenant/device. Use an in-process server and synthetic event source.

### Completion note

Software live-stream acceptance completed in merged PR #850; retain the explicit cursor-expiry snapshot, restart replay, authorization and freshness behavior.

---

## M4-MAIN-GUARD-POST-MERGE — Run the main-branch detective guard after merged pull requests

- GitHub issue: #552

### Original description

Extend the existing main guard to run after successful Authorized merge gate workflow_run completions, independent of GITHUB_TOKEN push/close-event suppression. Resolve the merged PR by exact workflow-run head branch and SHA, derive the audit range from the squash merge first parent and merge commit, reuse the latest successful guard baseline when ancestral, preserve Gateway workflow_dispatch compatibility, and keep the detector read-only and explicitly non-preventive. Recognize valid GitHub-qualified closing references such as `Fixes owner/repo#123` so existing linked issues do not produce false positives.

### Completion note

No completion note recorded.

---

## M4-MAIN-GUARD-RANGE — Resolve main-guard audit ranges from authorized merge workflow metadata

- GitHub issue: #733
- Responsible actor: Repository agent or contributor

### Original description

Replace the incorrect assumption that Authorized merge gate workflow_run metadata identifies the PR head branch/SHA. Resolve either a pre-merge main baseline or an exact merged main commit, use the latest successful detective-guard baseline when ancestral, detect unassociated current-main commits, and make no-op gate completions harmless. Preserve push and Gateway dispatch behavior.

### Completion note

Completed and verified in PR #734.

---

## M4-MECHANICAL-INTEGRATION — Define the mechanical, optical and electrical assembly contract.

- GitHub issue: #618
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed in PR #690; exact-head T1, documentation CI, commit identity and authorized merge gate passed.

---

## M4-PHYSICAL-COVERAGE-PREP — Map physical M4 test coverage and acceptance criteria

- GitHub issue: #574
- Responsible actor: Repository agent

### Original description

Repository-only preparatory work. Does not authorize external activity or claim external evidence.

### Completion note

Map physical criteria to procedures, observables and evidence fields while leaving hardware-specific limits unset.

---

## M4-PHYSICAL-EVIDENCE-TEMPLATES — Prepare physical HIL and power evidence templates

- GitHub issue: #573
- Responsible actor: Repository agent

### Original description

Repository-only preparatory work. Does not authorize external activity or claim external evidence.

### Completion note

Publish empty, fail-closed templates for #80 and #195 without implying physical execution.

---

## M4-PLAN-EXTENSION — Map the device integration and signal-processing backlog into the canonical task graph.

- GitHub issue: #629
- Responsible actor: Repository agent or contributor

### Original description

Plan/test integrity only; does not change physical M4 or scientific M5 acceptance.

### Completion note

Map Issues #612–#628 to the M4 task DAG and extend regression tests for Epic #611.

---

## M4-PLAN-GRAPH-CI — Validate canonical hardware backlog hierarchy and plan graph in documentation CI.

- GitHub issue: #609
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository workflow integrity only; does not change physical M4 or scientific M5 acceptance.

### Completion note

Implement explicit parent Epic support in the plan seeder and validate the canonical task graph in documentation CI.

---

## M4-PLAN-SEED-RETRY — Make Gateway-dispatched plan seeding retryable with a unique, non-secret attempt nonce.

- GitHub issue: #631
- Responsible actor: Repository agent or contributor

### Original description

Workflow correlation and plan reconciliation only; does not change hardware or scientific acceptance.

### Completion note

Add a unique non-secret workflow_dispatch attempt nonce so an explicitly retried plan-seed request has a distinct Gateway semantic claim.

---

## M4-POWER-LIFECYCLE — Research power budget, brownout behavior, and safe energy lifecycle

- GitHub issue: #189

### Original description

Research a conditional, vendor-neutral power lifecycle architecture and reproducible physical measurement method. Datasheet examples are illustrative only; the research is not gated by ADR 0010 and does not select components, thresholds, or a BOM.

### Completion note

No completion note recorded.

---

## M4-POWER-MANAGER — Implement the profile-driven battery and power manager.

- GitHub issue: #616
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #652; exact-head T1, Rust host tests, Python acceptance tests and documentation CI passed.

---

## M4-POWER-RECOVERY-SOFTWARE — Implement power-fail-safe journal and deterministic boot recovery

- GitHub issue: #529

### Original description

Implement an abstract, no_std-compatible persistence contract and deterministic journal/recovery algorithm with fault-injected storage. Do not select flash geometry or claim physical atomicity; selected-device power-loss validation remains in #195.

### Completion note

No completion note recorded.

---

## M4-PPG-MAX30102 — Implement the MAX30102 alternative PPG driver.

- GitHub issue: #589
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed by PR #676; MAX30102 RED/IR FIFO decoding, register limits, recovery, conformance, and second-vendor no_std checks are verified. Physical optical performance remains unverified.

---

## M4-PPG-MAX86141 — Implement the MAX86141 PPG driver behind the existing raw sensor port.

- GitHub issue: #588
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed by PR #673; MAX86141 FIFO/status and recovery tests passed. Physical sensor qualification remains a separate hardware acceptance gate.

---

## M4-PPG-QUALITY — Implement PPG signal quality and preprocessing.

- GitHub issue: #622
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #702; exact-head T1 and required checks passed.

---

## M4-PRODUCT-PLAN-REGISTRATION — Register hardware-independent product work packages in the canonical DAG

- GitHub issue: #807
- Responsible actor: Repository agent/contributor with repository write access

### Original description

Canonical task-DAG registration only. It does not complete #803–#806 and does not alter physical M4 or scientific M5 acceptance.

### Completion note

Registration and dependency graph verified by merged PR #824; keep the registered software work packages independently tracked.

---

## M4-PROFILE-BUDGETS — Enforce per-profile CPU, RAM, timing, queue and energy budgets.

- GitHub issue: #627
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #718; exact-head T1 and required checks passed.

---

## M4-PROFILE-DASHBOARD-RESOLVER — Expose the native hardware profile compatibility resolver to the Dashboard.

- GitHub issue: #669
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Verified: PR #672 merged at fed8117c54a2b27dc4553ef0db7e6eb34885607a; exact-head T1 CI, documentation validation and authorized merge gate passed.

---

## M4-PROFILE-ONBOARDING — Implement the user-facing hardware profile onboarding wizard.

- GitHub issue: #584
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed by merged PR #666. The Dashboard preview is explicitly declarative; native resolver integration is tracked separately by M4-PROFILE-DASHBOARD-RESOLVER (#669).

---

## M4-PROFILE-REGISTRY — Implement the local durable versioned hardware profile registry.

- GitHub issue: #583
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed and merged in PR #663; the local profile registry is software evidence only and does not establish physical hardware support.

---

## M4-PROFILE-RESOLVER — Implement deterministic compatibility and capability resolution.

- GitHub issue: #582
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed and merged in PR #643; declarative compatibility is software evidence only and does not establish physical support.

---

## M4-PROFILE-SCHEMA — Implement the versioned hardware profile and device descriptor schemas.

- GitHub issue: #581
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed in PR #642; schema validation is software evidence only and does not establish physical support.

---

## M4-PULL-AND-RUN — Complete versioned Pull-and-Run OCI product delivery

- GitHub issue: #769
- Responsible actor: Repository agent/contributor with repository write access

### Original description

Deliver an offline-capable OCI image and source-free operations for the complete software-only product; do not claim physical, clinical or safety acceptance.

### Completion note

Verified by GitHub Release v0.1.3 from main SHA b633b80a9c184594863cb5450e4aedf00e81fafb; OCI image digest sha256:51f305c352c2767c4f90542d769f00248c7da5d6ceba69117eb506b8badb1af1; release-manifest.json and release-manifest.sha256 assets verified; Buildx SBOM/provenance generated; offline pull-and-run, non-root, restart and backup/restore smoke passed in run #50478018528.

---

## M4-REMOTE-DEPLOYMENT — Implement opt-in hardened remote Gateway deployment.

- GitHub issue: #601
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Merged PR #727; exact-head T1 and Commit Identity checks passed.

---

## M4-RESPONDER-APPLICATION — Build a phone-first offline-capable responder application

- GitHub issue: #806
- Responsible actor: Repository agent/contributor

### Original description

Software-only responder experience. Simulated location is visibly marked; no GPS hardware, map API, native app store, carrier, push provider or live dispatch account is required for acceptance.

### Completion note

Responder application and safe handoff completed in merged PR #853; browser E2E verifies authorized recipient selection, transfer, new-responder acceptance, keyboard timeline and offline conflict behavior.

---

## M4-SECOND-MCU-BSP — Add a second-vendor MCU/BSP compile-only reference target.

- GitHub issue: #613
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed and merged in PR #650; target-build verification is software-only and physical status remains UNVERIFIED.

---

## M4-SENSOR-ECOSYSTEM-ROADMAP — Define the universal sensor-driver ecosystem, evidence model, and staged platform coverage roadmap.

- GitHub issue: #794
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. This research/software task expands the vendor-neutral sensor ecosystem; it does not select a physical BOM or alter physical M4/HIL or scientific M5 gates.

### Completion note

No further work remains in this research package; implement concrete device families through dependent issues and preserve the evidence ladder.

---

## M4-SENSOR-FUSION — Implement multimodal fusion and a network-independent local alert policy.

- GitHub issue: #626
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #717; exact-head T1 and required checks passed.

---

## M4-SENSOR-TELEMETRY-INGEST — Ingest bounded synthetic sensor telemetry through the Gateway

- GitHub issue: #802
- Responsible actor: Repository agent/contributor with repository write access

### Original description

Hardware-independent typed sensor-window ingestion. Accept only SYNTHETIC or NON_HUMAN_BENCH sources with human_data=false; HUMAN and UNKNOWN remain rejected. Durable ACK follows commit, replay is bounded and boot-scoped, and existing operational metadata guarantees remain intact.

### Completion note

Completed and verified by merged PR #808; preserve the synthetic/non-human source boundary and exact provenance contract.

---

## M4-SPO2-ESTIMATOR — Implement a constrained SpO2 estimator with explicit validity limits.

- GitHub issue: #624
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #611. Software/architecture scope only; physical and scientific acceptance remain separately gated.

### Completion note

Completed by PR #716; exact-head T1 and required checks passed.

---

## M4-TELEMETRY-VIEW — Implement bounded telemetry charts and authorized trace inspection.

- GitHub issue: #597
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed and verified in PR #732.

---

## M4-UPSTREAM-DELIVERY-SOFTWARE — Implement bounded durable gateway outbox and provider-neutral delivery scheduler

- GitHub issue: #544

### Original description

Implement an opt-in SQLite outbox atomically coupled to accepted synthetic operational events, bounded event/byte admission with reserved fault/alert capacity, provider-neutral bounded batch delivery, durable-ack-only removal, retry/backoff, quarantine and payload-free metrics. No real upstream endpoint, credentials, human-data export, device-side queue, physical HIL, or monotonic expiry claim is included.

### Completion note

No completion note recorded.

---

## M4-UPSTREAM-HTTPS-TRANSPORT — Implement explicit mTLS HTTPS adapter for the synthetic-only gateway outbox

- GitHub issue: #547

### Original description

Add an opt-in provider-neutral HTTPS/mTLS client adapter with strict bounded request/response parsing, redirect/proxy denial, authenticated durable-commit acknowledgement handling, and deterministic tests. No endpoint, credentials, deployment, human-data export, or actual upstream service is selected.

### Completion note

No completion note recorded.

---

## M4-VIRTUAL-HARDWARE — Implement profile-driven virtual hardware and deterministic multi-device fixtures.

- GitHub issue: #594
- Responsible actor: Repository agent or contributor

### Original description

Part of Epic #580. Repository-owned software scope; does not change the separate physical M4 exit gate #81 or M5 entry requirements.

### Completion note

Completed by PR #674; deterministic profile-driven simulation and SIMULATED-versus-PHYSICAL-HIL separation are tested. Physical HIL acceptance remains separate.

---

## M5-DATA-FLOW-PREP — Inventory project data flows and data categories

- GitHub issue: #569
- Responsible actor: Repository agent

### Original description

Repository-only preparatory work. Does not authorize external activity or claim external evidence.

### Completion note

Derive current and proposed data flows from repository evidence and record unresolved facts in ADR 0027.

---

## M5-PRIVACY-MATRIX-PREP — Map preliminary privacy, ethics and data-rights requirements

- GitHub issue: #570
- Responsible actor: Repository agent

### Original description

Repository-only preparatory work. Does not authorize external activity or claim external evidence.

### Completion note

Add sourced conditional requirements and a jurisdiction-unknowns matrix to ADR 0027.

---

## M5-PROTOCOL-DRAFT-PREP — Draft the confirmatory protocol with unresolved decisions explicitly unset

- GitHub issue: #571
- Responsible actor: Repository agent

### Original description

Repository-only preparatory work. Does not authorize external activity or claim external evidence.

### Completion note

Prepare the protocol skeleton; keep all unsupported decisions UNSET and execution unauthorized.

---

## M5-PROTOCOL-INTEGRITY-PREP — Validate protocol structure and local integrity

- GitHub issue: #572
- Responsible actor: Repository agent

### Original description

Repository-only preparatory work. Does not authorize external activity or claim external evidence.

### Completion note

Add structural, consistency, UNSET and SHA-256 regression tests; do not create signatures or timestamps.

---

## M5-RELEASE-WORKFLOW — Implement sanitized GitHub Release evidence workflow and allow-list

- GitHub issue: #85

### Original description

Implement a manually triggered, least-privilege workflow that publishes only allow-listed sanitized derived evidence to GitHub Releases. Infrastructure implementation and CI verification may proceed before M5-ENTRY, but every publication attempt must fail closed until M5-ENTRY is accepted. Physiological/confirmatory evidence additionally requires completed M5-ETHICS and M5-PREREG prerequisites, signed/timestamped protocol provenance, and valid ethics/data-rights metadata. Require source SHA, protocol/version where applicable, manifest, evidence classification, and SHA-256 checksums. Reject raw human data, identifiers, recordings, restricted datasets, credentials, tokens, and private keys. Release assets are not immutable backups.

### Completion note

No completion note recorded.

---

## M4-SIM-SIGNAL-MODELS — Add deterministic raw signal-level PPG and IMU scenarios.

- GitHub issue: #888
- Responsible actor: Repository agent or contributor

### Original description

Add seeded synthetic raw PPG/IMU scenarios with explicit quality and fault semantics; do not generate physiological claims.

### Completion note

Implement the signal scenario API and deterministic HAL-contract tests.

---

## M4-SIM-BME280 — Add profile-driven synthetic BME280 environmental scenarios.

- GitHub issue: #889
- Responsible actor: Repository agent or contributor

### Original description

Add seeded BME280-only environmental fixtures using the existing raw environmental contract and preserving SIMULATED evidence.

### Completion note

Implement the BME280 fixture adapter and explicit profile-role behavior.

---
