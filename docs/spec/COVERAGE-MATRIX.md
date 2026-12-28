# Specification coverage and evidence matrix

Status: living traceability index for the canonical [Software Engineering Specification](ENGINEERING.md). It distinguishes documentary coverage from implementation and verification. Update this file in the same PR that changes project reality.

## Status semantics

- **DOCUMENTED**: a normative or explanatory contract exists.
- **IMPLEMENTED**: corresponding code/configuration exists.
- **TESTED**: named executable test passed.
- **CI_VERIFIED**: required workflow passed on the exact PR head SHA.
- **HARDWARE_VERIFIED**: physical hardware evidence exists.
- **SCIENTIFICALLY_VALIDATED**: approved scientific evidence exists.
- **BLOCKED / UNVERIFIED / NOT_STARTED / NOT_APPLICABLE**: see [AGENT-READINESS.md](AGENT-READINESS.md).

A row may have multiple states. Never infer a later state from an earlier one. This matrix is a navigation aid, not a substitute for reading the normative source.

## Canonical specification section coverage

| Canonical section | Subject | Detailed repository artifact(s) | Coverage status / qualification |
|---|---|---|---|
| 0 | Authority, document integrity, confidentiality | ENGINEERING.md; AGENTS.md; ADRs | DOCUMENTED; confidentiality boundaries are defined by the canonical policy |
| 1 | Purpose, intended use, limits | ENGINEERING.md; ENGINEERING-CONTRACT §1; ADR 0001 | DOCUMENTED; intended-use rationale and evidence limits are documented |
| 2 | System context and data flow | ENGINEERING.md; ENGINEERING-CONTRACT §3 | DOCUMENTED |
| 3 | Twelve components and boundaries | ENGINEERING.md; README architecture map | DOCUMENTED; most components NOT_STARTED |
| 4 | Core and numeric engineering contract | ENGINEERING.md; ENGINEERING-CONTRACT §6 | DOCUMENTED; numeric targets remain proposed |
| 5 | Sensor/HAL contracts | ENGINEERING.md; contracts/sensors/README.md; evidence-based sensor decision contract | IMPLEMENTED, TESTED, CI_VERIFIED for typed raw PPG/IMU ports and deterministic HAL simulator conformance (PR #124); MAX86141 and ICM-42686-P remain design-stage preferred candidates only; placement, board, sample rate, calibration and procurement remain UNVERIFIED |
| 6 | Signal processing and functional requirements | ENGINEERING.md; requirements.yaml; hazards.yaml; ADR 0029 | DOCUMENTED; IMPLEMENTED, TESTED and CI_VERIFIED for PPG quality/preprocessing (#622, PR #702), candidate HR estimation (#623, PR #715), constrained dual-channel SpO2 estimation (#624, PR #716), and IMU motion/fall-candidate processing (#711, PR #714). These are software candidates verified with synthetic/reference fixtures, not physiological or clinical validation. |
| 7 | Alerting, firmware scheduling and resilience | ENGINEERING.md; ENGINEERING-CONTRACT §§4,8; hazards; ADR 0022 | IMPLEMENTED, TESTED, CI_VERIFIED for the non-numeric alert FSM (PR #125); the hardware-independent power lifecycle state machine and firmware event coordinator are implemented; deterministic power-fail-safe journal/boot recovery is IMPLEMENTED, TESTED, CI_VERIFIED (Issue #529, PR #533); physical power verification remains pending exact assembly/HIL (#195); numeric thresholds remain disabled and UNSET |
| 8 | Telemetry protocol and channel | ENGINEERING.md; protocol.cddl; proto/README.md; ADR 0008; Issues #68/#69/#528/#196 | ADR 0008 defines the accepted normative v1.0 software wire contract and M2 codec work is verified; deterministic software IrDA SIR pulse engine and bounded adapter are IMPLEMENTED, TESTED, CI_VERIFIED (Issue #528, PR #532); physical link conformance remains pending exact assembly/HIL (#196) |
| 9 | Recording, storage, replay and API | ENGINEERING.md; evidence/README.md; gateway/README.md; ADR 0021; ADR 0023 | IMPLEMENTED, TESTED, CI_VERIFIED for the local synthetic-only SQLite WAL gateway, commit-before-local-ACK, idempotent local ingest, per-device replay, dashboard visibility, and Renode-to-gateway-to-dashboard E2E (#74–#77); this is not remote upstream delivery. ADR 0021 is PARTIALLY IMPLEMENTED: an opt-in bounded SQLite outbox, priority reservation, provider-neutral batch scheduler, durable-ack-only removal, retry/backoff, and payload-free quarantine are implemented for synthetic non-human operational events (#544). An opt-in mTLS HTTPS client adapter with strict bounded request/response handling is implemented (#547), but no real authenticated upstream service/endpoint/deployment is selected. Device-side durable queue, production retention/monotonic expiry, reconnect-stage handling, and physical power-loss guarantees remain NOT IMPLEMENTED or UNVERIFIED. Local synthetic/non-human trace package is implemented under ADR 0023/#391 |
| 10 | Simulator, datasets, Renode and HIL | ENGINEERING.md; eval/README.md; sim/README.md; hil/README.md; ADR 0005; ADR 0010; ADR 0011; ADR 0022 | Dataset-rights decision #54 is verified; deterministic software simulator is merged and CI-verified in PR #128; simulator-backed HIL software conformance #491/#492 and fail-closed physical evidence contract #494/#496 are merged; physical assembly bring-up and PHYSICAL-HIL remain NOT_RUN/BLOCKED by actual hardware and approved lab prerequisites (#80). |
| 11 | Safety, hazards, privacy and security | ENGINEERING.md; hazards.yaml; hazard, privacy and security contracts | DOCUMENTED preliminary; risk acceptance/review pending |
| 12 | Test strategy and quality | ENGINEERING.md; ENGINEERING-CONTRACT §9; ci-pr.yml | DOCUMENTED; only currently observed checks count as CI_VERIFIED |
| 13 | T0–T4 CI tiers | ENGINEERING.md; ENGINEERING-CONTRACT §10; .github/workflows; docs/spec/CI-BUDGET-CONTROLS.md | T1 admission is exact-head verified and uses the run-ID FIFO queue in ADR 0032 / Issue #1103; exact-head Supervisor T0 and all existing required checks remain independent gates. CI optimization PRs #159/#160 merged; baseline T1 33s (run #46115967968), optimized T1 21s (run #46122535524 attempt 2, head `b81516d6a87327d8479cb19e9dc84f668ccda0e6`), 235 Python tests passed. Path classifier 10s; docs validation 11s; stable Cargo cache 12 MB, 1s restore. Docs-only runtime admission is exercised by PR #161. T2–T4 remain milestone-gated; no billing guard or usage enforcement is planned. |
| 14 | Git, review, release and repository policy | ENGINEERING.md; AGENTS.md; AGENT-CONTRACT.md; AGENT-READINESS.md; ADR 0004; ADR 0025; ADR 0026; Issue #4; Issue #552 | Exact-head CI/T0 merge workflow and main-guard for `push`, Gateway `workflow_dispatch`, and successful `Authorized merge gate` `workflow_run` completions are DOCUMENTED/IMPLEMENTED. Live evidence: PR #553 merged at `a7c1b886`; its `pull_request_target` close event did not create a main-guard run, while the `workflow_run` event did fire (M1/M2 gate acceptance run #49065379661). PR #554 then triggered main-guard run #49065979671, which resolved the PR by exact head branch/SHA and audited from baseline `8b3561c89596bd3b6ba1c145a7d60301ac15bb56` through merge SHA `746e3ce4`. That audit exposed a false positive on PR #521's valid `Fixes owner/repo#520` reference; PR #555 added the parser fix and regression test and merged at `f02358615753b279fd689ccf210520347cc0e756`. Post-merge main-guard run #49066343695 then succeeded from baseline `8b3561c89596bd3b6ba1c145a7d60301ac15bb56` through that merge SHA, verifying 28 linear Conventional Commits, each linked to a merged PR and Issue. Live readback on 2026-12-13: repository visibility is Public; the `main` branch protection endpoint reports `protection.enabled=false` and `required_status_checks.enforcement_level=off`. The qualified Gateway installation has `issues:read` and `metadata:read` only, so Rulesets are UNVERIFIED, not absent. Do not claim server-side protection or absence of Rulesets. Main-guard is detective only and cannot prevent direct pushes; workflow controls remain compensating only. |
| 15 | Scientific evidence and publication | ENGINEERING.md; eval/; evidence/README.md; evidence/index.jsonl and schema-v2 manifests | Implementation-verification baseline template is merged in PR #126; protocol v2, the `m1-baseline` registry, and exact-SHA evidence workflow are merged in PR #168; synthetic metrics implementation is merged in PR #130; T4 guard is verified in PR #154; independent synthetic event pipeline is merged in PR #218. M1 run #46863264729 (code SHA `fb4b0e52e3a4a7ec7219d570c804a3af89f9c96c`, 368 passed / 0 failed / 0 skipped) and #47263788501 (code SHA `06bc057da65dc30e19f0079166b9aea6cba49e46`, 404 passed / 0 failed / 1 skipped) are indexed and have schema-v2 manifests with `validation_level=implementation`; M1-GATE #65 was accepted via PR #296. These are software implementation-verification records only. T4 experiment #64 remains unrun; no detector-performance result, physiological accuracy, or scientific validation is available. No GitHub Release has been published. |
| 16 | M0–M5 roadmap and phase boundaries | ENGINEERING.md; ACCEPTANCE.md; archived STATUS.md; AGENTS.md; AGENT-READINESS.md; ADR 0014; ADR 0024 | M0-CLOSEOUT #51, M1-GATE #65, M2-GATE #71, and M3-GATE #77 are closed within their recorded scopes. M0 acceptance reconciliation is not an exit gate (Issue #4, #51; ADR 0024). Native GitHub milestone objects M0–M3 still have `state=open` with zero open issues; M4 is open with 6 open issues. M5 is open: Gateway GH-017 reported 8 open / 0 closed, but live issue enumeration returns 7 open (#42, #82, #83, #84, #86, #87, #88) and 1 closed (#85), so its aggregate count is inconsistent and must not replace the issue inventory. The qualified Gateway installation has `issues:read` only and cannot perform the `issues:write` milestone closure action, so M0–M3 remain administratively open. M4-GATE #81 remains open pending physical tasks #80/#195/#196. M5-ENTRY #82 remains open and gated by #81; ethics, consent, data rights, preregistration, and scientific validation remain separate prerequisites. STATUS.md is a historical snapshot, not the live status source. |
| 17 | Evidence-backed decisions and unresolved assumptions | ENGINEERING.md; HUMAN-GATES.md; ADRs | DOCUMENTED; unresolved assumptions remain explicit until evidence closes them; no separate owner attestation is required |
| 18 | Agent first-arrival and execution | ENGINEERING.md; AGENTS.md; AGENT-READINESS.md; AGENT-ORCHESTRATION.md; ONBOARDING-TEST.md; tools/task_graph.py; tools/worker_runtime.py | DAG validator, issue seeder, native dependency reconciliation, milestone gates, decision-provenance validation and evidence-governed orchestration are merged (PR #102/#103); hosted T1 CI_VERIFIED; external local worker command execution was NOT RUN in this connector session; Blind Onboarding is complete (PR #99) |
| 19 | References and external source handling | ENGINEERING.md; component contracts; ADRs | DOCUMENTED policy; dataset rights proposal in ADR 0005 (PR #104), sensor candidate datasheets in ADR 0006 (PR #105); engineering options are resolved through ADRs; external data rights remain applicable |
| 20 | Specification change control | ENGINEERING.md; AGENT-READINESS.md; ci-pr.yml | DOCUMENTED; evidence-backed decision under ADR 0017; no owner-attestation ceremony |
| 21 | Detailed source obligations: account assumptions, technology profile, runtime diagnostics, test tools, CI cost controls, Git/backup/publication, security lifecycle, evidence manifest and private-material exclusions | ENGINEERING.md §21; AGENTS.md; ACCEPTANCE.md; HUMAN-GATES.md; Issue #4; CI-BUDGET-CONTROLS.md; evidence/MANIFESTS.md; ADR 0016 | Orchestration and sanitized manifest controls CI_VERIFIED (PR #15/#20); two-slot T1 admission and issue-driven loop are implemented in PR #31; post-reconciliation exact-head CI verification passed on PR #132; sanitized Release asset retention DOCUMENTED (ADR 0016); publication implementation belongs to M5 evidence workflow and is not an M0 gate |

## System and architecture

| Domain | Normative source | Implementation / evidence location | Current state | Gap / next proof |
|---|---|---|---|---|
| Purpose, intended use, non-medical limitation | ENGINEERING.md §1; ENGINEERING-CONTRACT §1 | README, specification, ADR 0001 | DOCUMENTED | Document the rationale, uncertainty, evidence level, and applicable external obligations whenever intended use or claims change. |
| Twelve components and responsibilities | ENGINEERING.md §3 | README; component directories | DOCUMENTED; mostly NOT_STARTED | Implementation is outside current phase. |
| Data flow and dependency direction | ENGINEERING.md §2; contract §§3,6 | crates and adapters | DOCUMENTED; partial skeleton | Architecture tests in future implementation phase. |
| Multi-agent engineering orchestration | ENGINEERING.md §18; AGENT-ORCHESTRATION.md | `tools/task_graph.py`; `tools/worker_runtime.py`; `tests/test_task_graph.py` | DAG validator CI_VERIFIED (PR #15); issue graph, worker adapter, native dependency checks and serialized merge path merged (PR #31) | A real worker requires a configured HELMET_AGENT_COMMAND runner. No peer reviewer session is part of the workflow. |
| Shared deterministic Rust core | ENGINEERING.md §4 | crates/helmet-core | IMPLEMENTED for timestamp, sequence, and input-validity primitives plus the non-numeric alert FSM; physiological estimators and algorithm parity remain NOT_STARTED | M1-CORE is merged and CI_VERIFIED (PR #121); physiological estimators remain NOT_STARTED; Python batch parity bridge is merged and CI-verified in PR #127. |
| HAL ports and adapters | ENGINEERING.md §5 | crates/helmet-hal; contracts/sensors | IMPLEMENTED, TESTED, CI_VERIFIED typed raw-sample ports and simulator conformance (PR #124); physical drivers and sensor-specific configuration remain UNVERIFIED | Sensor-specific adapters remain blocked on exact sensor/placement identification and HIL evidence. |
| Python binding uses same Rust core | ENGINEERING.md §3, §6 | crates/helmet-py | IMPLEMENTED, TESTED, CI_VERIFIED in PR #127 | Dependency-free Rust batch-process bridge; offline Python evaluation only, not real-time. |
| Firmware/Embassy, timers, DMA, watchdog, local alert | ENGINEERING.md §7 | firmware/ | NOT_STARTED | Board/peripheral selection requires an evidence-backed ADR and identified hardware; procurement remains an external prerequisite. |
| Simulator and deterministic fault injection | ENGINEERING.md §10 | sim/ | IMPLEMENTED, TESTED, CI_VERIFIED in PR #128 | Seeded opaque raw-count replay and explicit fault injection; software-only, not physiological or hardware simulation. |
| Gateway, local-first SQLite WAL, API and replay | ENGINEERING.md §9 | gateway/ | NOT_STARTED | Service, recovery, authentication, replay and E2E tests. |
| Dashboard, stale/fault visibility and replay | ENGINEERING.md §9 | dashboard/ | NOT_STARTED | UI and accessibility/E2E acceptance. |
| HIL and driver conformance | ENGINEERING.md §10 | hil/ | GENERIC SOFTWARE CONFORMANCE IMPLEMENTED / PHYSICAL-HIL NOT RUN | Simulator-backed role-contract conformance (#491) and the profile-neutral physical evidence schema/validator (#494) are CI-verified. Physical bring-up and device-driver conformance remain pending an identified, reviewed profile/assembly, calibrated instruments and an approved procedure. ADR 0010/#79 is optional candidate research, not a required hardware selection. |

## Sensor, signal-processing, alert, and protocol contracts

| Domain | Normative source | Implementation / evidence location | Current state | Gap / next proof |
|---|---|---|---|---|
| Sensor model, revision, units, range, noise, sample rate, calibration | ENGINEERING.md §5; contracts/sensors | contracts/sensors; helmet-hal | DOCUMENTED template; no approved sensor | Datasheet-based contract, compatibility analysis, and HIL evidence. |
| PPG HR and motion-artifact rejection | ENGINEERING.md §6.1; ADR 0029 | crates/helmet-core/src/ppg/{quality,preprocess,heart_rate}.rs; tests/test_ppg_quality.py; tests/test_heart_rate_estimator.py | IMPLEMENTED, TESTED, CI_VERIFIED as a quality-gated candidate estimator with bounded windows, explicit uncertainty/confidence and UNAVAILABLE states (#622/#623; PR #702/#715). | Synthetic/reference vectors and software properties are verified. Physiological accuracy, real sensor calibration/placement and M5 validation remain unverified. |
| SpO2 and invalid-estimate rejection | ENGINEERING.md §6.2; ADR 0029 | crates/helmet-core/src/ppg/spo2.rs; tests/test_spo2_estimator.py | IMPLEMENTED, TESTED, CI_VERIFIED as a constrained dual-channel candidate estimator (#624; PR #716). It requires exact profile-declared red/IR channels, sensor calibration binding, algorithm-tuning provenance, quality and explicit validity limits. | Synthetic ratio/reference and invalidity tests are software evidence only. Physiological accuracy, reference-instrument comparison and M5 validation remain unverified. |
| IMU orientation, impact/fall/stillness | ENGINEERING.md §6.3; ADR 0029 | crates/helmet-core/src/imu/{motion,fall_candidate}.rs; tests/test_imu_motion_candidate.py | IMPLEMENTED, TESTED, CI_VERIFIED for motion features and fall-candidate state transitions (#711; PR #714). The output is never a confirmed-fall classification. | Synthetic trace tests verify software semantics only. Mounting/orientation, field sensitivity, physical validation and M5 evidence remain separate. |
| Alert FSM, debounce, hysteresis, latch, fault precedence | ENGINEERING.md §6.4; hazards HAZ-05/09 | helmet-core | IMPLEMENTED, TESTED, CI_VERIFIED | Non-numeric transition/latch/fault-precedence FSM in PR #125; no thresholds or output activation. |
| Thresholds, timing and numeric performance targets | ENGINEERING.md §§6–7; HUMAN-GATES | requirements.yaml; ADRs | PROPOSED / UNVALIDATED | Evidence-backed rationale ADR, executable tests, and safety analysis. |
| Protocol schema and versioning | ENGINEERING.md §8; proto/README.md | proto/protocol.cddl | DRAFT only | Normative byte-level ADR, golden vectors, fuzz tests, and threat-model verification for security-sensitive fields. |
| Framing, CRC, max length, unknown fields, error policy | ENGINEERING.md §8 | helmet-proto; proto | NOT_STARTED; BLOCKED | Define all parameters; golden vectors and fuzz tests. |
| MAC, replay protection, key management, confidentiality | ENGINEERING.md §8, §11 | helmet-proto; security docs | BLOCKED on threat-model decision | Audited cryptographic design and key lifecycle. |
| IR FEC and packet-loss handling | ENGINEERING.md §8, §10 | proto; sim | OPTIONAL / NOT_STARTED | Version separately; channel simulation and physical link tests. |
| Recording schema, Parquet, manifest, replay | ENGINEERING.md §9, §15 | gateway; eval; evidence | DOCUMENTED; NOT_STARTED | Versioned schema and synthetic round-trip tests. |

## Safety, verification, CI, governance and science

| Domain | Normative source | Implementation / evidence location | Current state | Gap / next proof |
|---|---|---|---|---|
| Requirement IDs and hazard links | ENGINEERING.md §6; contract §5 | requirements.yaml; hazards.yaml | DOCUMENTED; trace tool IMPLEMENTED | Keep every change traceable. |
| FMEA detection, mitigation and verification | ENGINEERING.md §11 | hazards.yaml | DOCUMENTED preliminary | Software state invariants are tested; physical risk controls and residual-risk acceptance remain pending. |
| Unit/property/FSM/golden/differential/fuzz/mutation | ENGINEERING.md §12 | crates/*/tests; tests; eval | Foundation smoke/unit tests only | Future implementation work. |
| Renode and fault injection | ENGINEERING.md §10, §12 | sim; firmware; hil | NOT_STARTED | Emulator integration; implementation verification only. |
| HIL and calibration | ENGINEERING.md §10 | hil; evidence | BLOCKED | Physical hardware and approved procedure. |
| T0/T1/T2/T3/T4 | ENGINEERING.md §13 | .github/workflows; docs/spec/CI-BUDGET-CONTROLS.md | Prior one-active policy CI_VERIFIED; two-slot admission was CI_VERIFIED on pre-reconciliation PR #31 head; post-reconciliation exact-head CI passed on PR #132; no billing guard | No billing integration or monthly cap is planned; CI_MODE is admission policy only. |
| Docs validation on PR | ENGINEERING.md §13; ci-pr.yml | tools/docs_check.py | CI_VERIFIED on exact passing PR SHA (PR #9 T1 run #31 verified documentation integrity on `23b9473ac76b2028d2e4974cea311596e34f242a`) | Keep exact SHA/run evidence. |
| Dependency/license, secrets, strict Python lint, SBOM | ENGINEERING.md §13 | workflows/config | NOT_STARTED / UNVERIFIED | Add executable pinned checks in a later governance task. |
| Python lockfile decision | pyproject.toml; ADR 0003 | docs/adr/0003-python-lockfile-policy.md | RESOLVED for current dependency-free scaffold | Any future Python dependency requires a pinned uv-generated lockfile and locked CI validation. |
| Git branching, review, main guard | ENGINEERING.md §14; AGENTS.md; main-guard.yml | tools/main_guard.py; tests/test_main_guard.py; tests/test_ci_workflow.py; GitHub workflow | Push, Gateway workflow_dispatch, and successful Authorized merge gate workflow_run policy detection IMPLEMENTED, UNIT_TESTED, and CI_VERIFIED. The workflow_run trigger is confirmed by run #49065379661 and main-guard run #49065979671; the pull_request_target close event did not fire for PR #553's GITHUB_TOKEN merge. The guard resolves the merged PR by exact head branch/SHA and audits from the last successful main-guard run when ancestral, otherwise from the merge commit first parent. PR #521's valid GitHub-qualified `Fixes owner/repo#520` reference exposed a parser false positive; PR #555 adds support and regression coverage; successful post-merge run #49066343695 verified 28 commits from baseline `8b3561c89596bd3b6ba1c145a7d60301ac15bb56` through merge SHA `f02358615753b279fd689ccf210520347cc0e756`. Live runs #7/#8/#9 verified PR #11/#12/#13 squash merges. Server-side branch protection is disabled and Rulesets remain UNVERIFIED; direct-push risk accepted. | Checks rewritten history, one-parent linearity, Conventional Commit subject, merged PR targeting main, and Issue references including fully qualified GitHub closing syntax (`Fixes owner/repo#123`). Detective only; it cannot prevent a push. |
| Size guard and negative test | ENGINEERING.md §14; Issue #4 | tools/size_guard.py; tests/test_size_guard.py | IMPLEMENTED and TESTED | T1 run #31 passed on PR #9 head `23b9473ac76b2028d2e4974cea311596e34f242a`: 300 KiB rejection, exact 200 KiB boundary acceptance, and raw CSV rejection on isolated temporary repositories. |
| CI admission policy | ENGINEERING.md §13–14; Issue #4; ADR 0014 | docs/spec/CI-BUDGET-CONTROLS.md; .github/workflows; justfile | Two-slot admission policy CI_VERIFIED on PR #31 exact head; CI_MODE is owner-managed admission input | No project-specific billing integration, monthly cap, or usage meter will be built. |
| Repository bootstrap | ENGINEERING.md §14; Issue #4 | tools/bootstrap_repo.py; tests/test_bootstrap_repo.py; justfile; .github/ISSUE_TEMPLATE | IMPLEMENTED, UNIT_TESTED, CI_VERIFIED; PR #13 T1 run #41 passed on exact head `4f76cf55ca206241e0a46c13dc6806fe0d67a6f9`. Live account application/read-back UNVERIFIED. | Dry-run default; tests cover no-mutation dry run, apply convergence, idempotency, and invalid repo input. `--apply` reconciles labels/milestones/merge settings and verifies read-back; branch protection, secrets and external repos are excluded. |
| Run evidence manifest | ENGINEERING.md §§9,15,21.8; Issue #4 | evidence/manifest.schema.json; evidence/MANIFESTS.md; tools/evidence_manifest.py; tests/test_evidence_manifest.py | Manifest schema/validator IMPLEMENTED, TESTED, CI_VERIFIED (PR #20 T1 run #49, exact head `781b651fd735e8ef18ae4b3e72dba29cda767576`) | Validator is a guardrail; human privacy review and approved publication archive remain required. GitHub Release assets are not immutable backups. |
| Sanitized evidence publication | ENGINEERING.md §§9,15,21.8; ADR 0016 | GitHub Releases; M5 evidence workflow (planned) | DOCUMENTED; implementation belongs to M5 and is not an M0 gate | Publish allow-listed derived bundles with source SHA, manifest, classification, and checksums; never claim immutability. |
| Scientific preregistration, ethics, data rights, claims | ENGINEERING.md §15; ACCEPTANCE M5 | eval; evidence | NOT_STARTED / BLOCKED | Approved protocol, ethics/data permission, reference instruments and independent rerun. |
| Confidentiality and agent prompt hygiene | ENGINEERING.md §§0,11,18; AGENTS.md | repo-wide | DOCUMENTED | Review every artifact and CI log before publishing. |

## M4-S11 disaster-recovery coverage — Issue #977

| Requirement / control | Implementation pointer | Verification pointer | Current evidence |
|---|---|---|---|
| FR-08 — durable Gateway state and recoverable local volume | `container/volume.py`; `tools/dr/worker.py`; `tools/dr/cli.py` | `tests/test_disaster_recovery.py`; ADR 0036 | IMPLEMENTED on `feat/issue-977`; focused tests and exact-head CI pending |
| NFR-06 — recovery after process, host, or storage loss | `tools/dr/cli.py`; `tools/dr/systemd/`; `docs/operations/disaster-recovery.md` | Scheduled full backup, ledger, freshness check, and scratch restore drill | IMPLEMENTED on branch; deployment-specific RPO/RTO remain candidates until measured on representative host/storage |
| Deletion and replay safety across restore | `gateway/store.py`; `gateway/data_lifecycle.py`; `central/store.py` | Tombstone and replay-watermark rollback tests in `tests/test_disaster_recovery.py` | IMPLEMENTED on branch; CI pending; restore selects a full snapshot with a fresh independent ledger captured after it; embedded baseline ledger is verified but is not a substitute |
| Production persistence inventory | `compose.yaml`; `tests/integration/compose.yaml`; `tests/integration/mosquitto.conf` | Inventory assertion in `tests/test_disaster_recovery.py` | Gateway and Central SQLite are in scope; PostgreSQL, Mosquitto, and Valkey are integration-only/ephemeral in the current topology; no production broker backup is claimed |
| Backup confidentiality and bounded retention | ADR 0036; `tools/dr/cli.py`; `tools/dr/systemd/` | Encrypted artifact checksum, age decrypt/restore drill, retention tests | Age-encrypted off-host artifacts and separate key custody are implemented in code; actual mount, key custody, and deployment configuration require host installation |

RPO/RTO values in ADR 0036 are explicitly non-binding candidates: Gateway/Central snapshot freshness 20 minutes, deletion-ledger freshness 2 minutes, and scratch restore-and-validation duration 60 minutes. Only observed backup age and measured scratch/production restore duration may be reported as evidence; CI rehearsal is not dedicated-host capacity evidence.

## Known foundation requirements

| ID | Description | Code/test pointer | Current evidence |
|---|---|---|---|
| SYS-01 | Strictly monotonic sample timestamps and sequence at core boundary | crates/helmet-core/src/lib.rs | IMPLEMENTED, TESTED, CI_VERIFIED on PR #121 exact head. |
| SYS-02 | Sensor unavailability is explicit fault, never healthy value | crates/helmet-hal/src/lib.rs; crates/helmet-hal/src/tests.rs | IMPLEMENTED, TESTED, CI_VERIFIED on PR #124 exact head; no physical driver is implied. |

## Coverage rules

1. Every requirement has a stable ID, owner, status, and verification method.
2. Every implemented requirement links to an executable test or justified human/hardware verification.
3. Every hazard links to requirements, detection, mitigation, and verification.
4. Planned/proposed requirements remain visible; mention in a document is not implementation.
5. TESTED requires a passing reproducible command. CI_VERIFIED requires exact PR head SHA.
6. HARDWARE_VERIFIED and SCIENTIFICALLY_VALIDATED require approved retained evidence and human sign-off.
7. Withdrawn/not-applicable requirements retain their IDs and rationale/approval.
8. A matrix row cannot claim a stronger status than its cited evidence.


## Requirement-to-artifact traceability

The following table maps requirement groups to their canonical artifacts and current evidence:

| Source obligation group | Canonical location | Evidence / status |
|---|---|---|
| Stateless cloud-agent constraint; private-repository assumptions and plan limits | §§0, 13, 14, 17, 18, 21.1 | Agent memory contract DOCUMENTED; private GitHub Free limitation verified and accepted; server-side enforcement unavailable and not pursued |
| Six design principles and hardware boundary | §§1–2, 5, 7, 15, 18, 21 | DOCUMENTED |
| Twelve components, purposes, toolchain and hardware dependencies | §§3, 21.2 | DOCUMENTED; implementation status remains per component matrix |
| Monorepo layout, shared core, sensor/protocol/recording/alert contracts | §§2–9, 21.2 | DOCUMENTED; byte-level and sensor contracts remain decision-gated |
| FR/NFR, verification methods, traceability, functional-core/hexagonal/type/numeric rules | §§4–6, 12, 21.3–21.4 | DOCUMENTED; numeric targets proposed, not selected or demonstrated |
| Hardware-free development, platform alternatives, nRF52840 candidate, simulator layers, datasets and sim-to-real limits | §§5, 10, 17, 21.2 | DOCUMENTED; physical parts and dataset licences pending |
| FMEA, alert semantics, real-time scheduling, diagnostics, privacy and security | §§7–11, 21.3, 21.7 | DOCUMENTED; evidence-backed ADRs and physical verification pending |
| Test families, tool candidates, quality gates, flaky-test policy | §§12, 21.4 | DOCUMENTED; only observed CI steps are CI_VERIFIED |
| CI tiers, monthly budget proposal, mode thresholds, cost tactics, billing API and Codespaces assumptions | §§13, 17, 21.1, 21.5 | DOCUMENTED as proposals; project-specific billing integration explicitly rejected by owner |
| Free-plan Git substitutes, branching, review, tags, backup, size policy and public export | §§14, 17, 21.6 | DOCUMENTED; private GitHub Free branch-protection limitation accepted; compensating controls are detective/workflow-only; Release retention documented; Release assets are not immutable backups |
| Supply-chain, agent token, key provisioning, debug lock, OTA/secure-boot boundary | §§11, 17, 21.7 | DOCUMENTED; device-specific implementation pending |
| Sanitized Release evidence, run manifest, claims, pre-registration, reproducibility, metrics and ethics | §§15, 21.8 | Release publication policy DOCUMENTED; publishing workflow, preregistration and human-data validation remain subject to external ethics, consent, data-rights and legal prerequisites in M5 |
| Ready-made private prompts and confidentiality restrictions | §§0, 18, 21.9 | Durable workflow requirements DOCUMENTED; private prompt text intentionally excluded |
| Milestones, risks, evidence and external prerequisites | §§16–18; ACCEPTANCE.md; HUMAN-GATES.md | DOCUMENTED; milestone completion remains evidence-gated |

A source obligation is not considered satisfied merely because it is mentioned: its implementation, test, CI, hardware, scientific and external-authorization states remain separate. The canonical specification deliberately replaces uncertain or account-dependent claims with explicit verification gates rather than presenting assumptions as facts.

## M4/M5 preparation deliverables — 2026-12-14

The following repository-only preparation work is now represented as executable plan tasks and GitHub Issues. These artifacts are not physical, legal, ethics, regulatory or scientific acceptance evidence.

| Deliverable | Issue | Artifact | Evidence boundary |
|---|---:|---|---|
| Repository data-flow and category inventory | #569 | [ADR 0027](../adr/0027-ethics-and-data-rights.md) | Preparatory draft; implemented, documented, proposed and unknown flows are separated. |
| Preliminary privacy, ethics and data-rights requirements | #570 | [ADR 0027](../adr/0027-ethics-and-data-rights.md) | Conditional source register; study jurisdiction and applicability remain UNVERIFIED. |
| Confirmatory protocol skeleton | #571 | [M5 protocol draft](../proposals/M5-PREREG.md); [protocol copy](../../evidence/protocols/confirmatory-v1.md) | Unsupported decisions are UNSET; no signature, timestamp or execution authorization. |
| Protocol structure and integrity checks | #572 | [protocol SHA-256 record](../../evidence/protocols/confirmatory-v1.sha256); tests/test_research_preparation.py | Local content integrity only; not a cryptographic signature or external timestamp. |
| Physical HIL evidence templates | #573 | [physical evidence record template](../hil-templates/physical-evidence-record.md) | Empty template remains NOT_RUN; no physical observation is claimed. |
| Physical M4 coverage map | #574 | [physical test coverage](../hil/physical-test-coverage.md) | Profile-specific limits remain UNSET; software/simulator evidence is not HIL. |
| Conditional IrDA SIR applicability | #575 | [IrDA applicability decision](../proposals/irda-sir-applicability.md) | Current disposition UNRESOLVED pending an identified profile; #196 remains conditional. |

The final M5 ethics task #83 still depends on M5-ENTRY #82 and consumes #569/#570. Final protocol task #84 still depends on #83 and consumes #571/#572. M5-ENTRY #82 remains gated by M4-GATE #81. None of these preparatory artifacts closes #80, #195, #196, #81, #82, #83 or #84, and no human-data collection is authorized.
