# Milestone acceptance checklist

A checked box means the stated evidence exists and is traceable to the named verification method. A planned command, directory, skipped workflow, unreviewed design, or historical status statement is not evidence.

**Gate semantics (ADR 0024):** this file is a cross-phase criterion/evidence inventory, not a second or hidden milestone gate. Executable milestone entry/exit is defined by the corresponding task in `docs/plan/plan.yaml` and its linked GitHub Issue dependencies. A checklist row blocks a milestone only when it is explicitly represented in that gate task's acceptance criteria and Issue dependency graph. An unchecked broad-inventory row does not independently reopen a closed gate. M0 acceptance reconciliation is not an M0 exit gate (Issue #4, Issue #51, and ADR 0024).

`docs/STATUS.md` is an archived historical snapshot and is not maintained as a live status ledger. Record current implementation/evidence coverage in [COVERAGE-MATRIX.md](COVERAGE-MATRIX.md), task state in the plan and live Issues, and immutable run provenance in `evidence/index.jsonl`.

## Documentation and specification completeness

- [x] Canonical `docs/spec/ENGINEERING.md` covers the source-document domains and is linked from README and agent instructions.
- [x] Every canonical section maps to at least one detailed repository artifact and a row in COVERAGE-MATRIX.md.
- [x] Authority order, normative language, unresolved engineering decisions, external prerequisites, confidentiality, change control, shared plan-registry path ownership, and post-merge main-guard behavior are reconciled by ENGINEERING.md and ADRs 0024–0026.
- [x] All 12 components have purpose, boundary, repository path, dependencies, and hardware status documented.
- [x] Requirements, hazards, sensor contracts, protocol, recording, alert FSM, privacy/security, test strategy, CI tiers, Git policy, scientific evidence, roadmap, and agent workflow are represented.
- [x] Unknown/proposed parameters remain explicitly pending; no inferred hardware, sensor, threshold, protocol, regulatory, or scientific decision is presented as selected or verified.
- [x] README, AGENTS.md, the archived STATUS.md, AGENT-READINESS.md, ENGINEERING-CONTRACT.md, ACCEPTANCE.md, ADR 0017, and COVERAGE-MATRIX.md agree on source authority and phase boundaries. STATUS.md is historical, not live.
- [x] Owner authorization for M0–M5 planning/implementation is recorded in Issue #4 and ADR 0014; milestone entry/exit gates and external prerequisites remain mandatory.
- [x] Documentation integrity validation checks canonical file presence, component placeholder documents, mandatory sections, and local links through the documentation CI path.
- [x] The independent first-arrival test in ONBOARDING-TEST.md passed in a separate clean session; see M0-ONBOARDING #48 and PR #99. A self-review or CI run alone is not treated as an independent test.
- [x] Evidence-backed engineering and research decisions are agent-owned under ADR 0017; no separate owner yes/no, delegated attestation, or peer-review ceremony is required. External legal, ethics, consent, data-rights, procurement, and safety prerequisites remain mandatory where applicable.

## M0 — Foundation

- [x] Agent contract, ownership, engineering contract, ADR inventory, evidence-based decisions, and new-agent onboarding are present and internally consistent.
- [x] Multi-agent orchestration roles, dependency DAG, non-overlapping path ownership, and execution evidence contract are documented; task graph validator tests passed in PR #15 T1 run #44 on exact head `6cd8714ff8b19c5d124210d13c8694e8b422b4db`.
- [x] Specification coverage matrix maps system obligations to normative sources, implementation/test status, CI evidence, hardware dependencies, and applicable external prerequisites.
- [x] Rust workspace and Python package checks run reproducibly; M1 implementation-verification run #46863264729 passed 355 Python + 13 Rust cases (368 total), with run #47263788501 providing a later 404-pass / 1-skip record.
- [x] Python dependency lockfile policy is documented in ADR 0003: no Python dependencies exist yet; any future dependency requires a generated lockfile, pinned uv version, and locked CI validation.
- [x] CI uses Ubuntu 24.04, least-privilege permissions, and pinned third-party actions in the required hosted paths.
- [x] Required T1 checks run on exact PR heads; docs-only changes have an explicit documentation validation path (PR #20 T1 run #49 and later exact-head PR validation).
- [x] The owner-authorized two-slot T1 admission policy (normal=2, lean=1, frozen=0 unless ci-allow) is implemented in PR #31 and exact-head CI passed on `b7f06e7e17798ea6b0e879b7ac3285e87b10a940` (`ci-pr` #301 and `ci-docs` #171).
- [x] Size guard rejects tracked files above 200 KiB and raw-data formats; isolated temporary-Git-repository tests prove 300 KiB rejection, exact-200-KiB acceptance, and CSV rejection (T1 run #29, exact PR head `6ba98e8efef4bf2d91a41b0ed934a4ba3d2882ba`).
- [x] Reviewed changes in the observed main history are delivered through PRs; no direct push was found in the reviewed history. The current branch-protection endpoint reports enforcement disabled, so the post-push guard is detective rather than preventive.
- [x] Idempotent repository bootstrap script, labels, milestones, issue templates, and repository merge settings are implemented and unit-tested; PR #13 T1 run #41 passed on exact source head `4f76cf55ca206241e0a46c13dc6806fe0d67a6f9`.
- [x] Historical M0 bootstrap readback confirmed labels, M0–M5 milestones, public visibility, squash-only/manual merge, auto-merge off, delete-branch-on-merge, wiki off, and projects off; see Issue #4. This records the setting at that time, not the current operating policy. The live repository metadata now reports `allow_auto_merge=true`; ADR-0004 and the authorized merge gate permit native squash Auto-merge after exact-head admission checks.
- [x] The post-push main guard rejects unassociated commits, non-linear history, non-Conventional-Commit subjects, and PRs without an Issue reference; T1 unit tests and live post-merge runs #7, #8, and #9 passed. It detects after the push and does not replace server-side protection.
- [x] CI budget enforcement, billing integration, and private backup/restore are explicitly excluded from M0 exit criteria. No peer code review or owner-attestation ceremony is used; material decisions are recorded under ADR 0017. `CI_MODE` is admission policy only, not a billing measurement.
- [x] Independent Blind Onboarding passed in a genuinely separate clean agent session; see ONBOARDING-TEST.md, Issue #48, and PR #99.
- [x] M0-CLOSEOUT #51 passed its declared gate after M0-ENTRY #50, M0-BOOTSTRAP #47, and M0-ONBOARDING #48 closed. PR #99 exact-head `ci-pr / t1` passed on `bcb8abdcb0f0e438fd5d54d7a18db246295f6e1d` with 177 tests; merge commit `d4935af5d71f483454f77b7d875ba9c63b64114f`. This gate does not require broad acceptance reconciliation.

## M1 — Core and simulator

- [x] Deterministic core interfaces, units, timestamp semantics, invalid-input semantics, and resource bounds are documented and verified by automated contract tests; M1 evaluation run #46863264729 passed 368/368 inventory cases.
- [x] Candidate sensor contracts are traceable to identified datasheets; simulator generators and HAL adapters conform to the same raw-data contracts (PR #124). MAX86141 and ICM-42686-P remain design-stage candidates only; final physical configuration and procurement remain unverified.
- [x] Conservative HR/SpO2 and motion/fall algorithm scope, source methods, trade-offs, and claim boundaries are recorded in ADR 0015 and covered by algorithm-acceptance tests. Numeric SpO2 and confirmed-fall outputs remain disabled.
- [ ] Physiological estimator implementation/benchmark against approved real reference methods; no M1 physiological accuracy or detector-performance result is claimed.
- [x] Safety transitions, fault cases, queue overflow, watchdog, and stale-state behaviours have acceptance tests.
- [ ] Differential tests using an independent reference and fixed seeds are not established by the indexed M1 manifests; deterministic seeds alone are not substituted for this criterion.
- [x] Simulation is labelled implementation verification, not accuracy validation; M1 manifests use `validation_level: implementation`.
- [x] PyO3 binding calls the exact Rust core and parity tests demonstrate equivalence.

## M2 — Protocol and firmware

- [x] Protocol schema and byte-level parameters are specified in ADR 0008 with versioned golden vectors, fuzzing, and deterministic replay tests.
- [x] Rust and Python codecs agree byte-for-byte on versioned, documented golden vectors.
- [x] Fuzzing, malformed-frame, replay, loss, duplication, corruption, and fault-injection checks are covered by the accepted software/emulator evidence.
- [x] The software cryptographic profile uses the pinned RustCrypto ChaCha20-Poly1305 implementation and fixed key/nonce/epoch semantics; no bespoke cryptographic primitive is used. The historical library audit is not represented as an audit of this exact release or product integration.
- [ ] Production key custody, secure-element selection, manufacturing enrollment, field provisioning, and operational rotation are not selected or verified.
- [x] Firmware boots in the documented Renode emulator; exact Tier 2 run #48824617469 passed. Emulator evidence is not a physical hardware claim.
- [x] Watchdog, DMA/timer scheduling, bounded queues, and local alert independence are covered by the accepted firmware/emulator evidence.

## M3 — Gateway and dashboard

- [x] Local-first storage, crash recovery, replay, authentication, authorization, privacy, retention, fault/stale states, and rate limits are tested.
- [x] End-to-end replay produces deterministic alert events; exact-source Tier 2 run #48839746524 and evidence PR #489 passed.
- [x] Opt-in HTTPS/mTLS client configuration is tested (PR #548): TLS 1.2+, peer/hostname verification, bounded parsing, proxy/redirect denial, and authenticated durable-commit acknowledgement. No live upstream service, endpoint, credential, or deployment is selected.
- [x] Privacy, retention, access, and deletion decisions are recorded in accepted ADR 0009 and verified by executable tests; applicable external legal/ethics/data-owner prerequisites remain separate.

## M4 — Hardware-ready

M4 is the final engineering milestone. Complete software-only work that does not require physical access independently of the physical acceptance run:

- [x] Deterministic software IrDA SIR pulse engine and bounded adapter pass host/fault-injection tests (Issue #528, PR #532); this does not select or verify a physical transceiver.
- [x] Power-fail-safe journal and boot-recovery algorithm pass storage fault-injection tests (Issue #529, PR #533); this does not prove a specific flash device's atomicity.
- [ ] Board, sensor, MCU, and optical/link components are physically identified and approved; candidate recommendations are not installed-part evidence.
- [x] Simulator-backed HIL software conformance and the fail-closed physical evidence contract are implemented (PRs #492/#496); no real-driver or physical HIL result is claimed.
- [ ] Real-driver conformance is run on the identified physical assembly.
- [x] The preparation-only bring-up checklist exists, and the synthetic recording round-trip is covered by the M3 E2E evidence (PR #489).
- [ ] Physical calibration procedure/results are bound to the selected assembly and calibrated equipment.
- [ ] Physical tests include sensor presence/self-test, power/brownout, watchdog, EMI, link, alert path, mounting, and battery duty-cycle.
- [ ] Physical test evidence identifies board/sensor revision, calibration, environment, procedure, result, and test operator/observer.

## M5 — Scientific evidence

M5 MUST NOT enter until M4-GATE #81 accepts the completed engineering and physical HIL evidence. Engineering design research used to implement M0–M4 is not M5 participant research.

- [x] Sanitized GitHub Release evidence workflow and allow-list are implemented (Issue #85, PR #262). No GitHub Release has been published; this infrastructure does not satisfy M5 scientific acceptance.
- [ ] Hypotheses, endpoints, exclusions, statistical analysis, and confirmatory claims are preregistered.
- [ ] Ethics approval, consent, data rights, dataset licences, and publication permissions are recorded.
- [ ] Confirmatory evaluation uses approved real data and identified reference instruments.
- [ ] Every paper claim links to reproducible manifests, immutable outputs, software/data versions, and analysis code.
- [ ] A reproducible independent rerun and explicit evidence-based decision are required before claims are submitted; external publication-venue review remains separate.
- [x] Simulation and public-dataset results are not presented as real-world physiological validation; no such claim is made.
