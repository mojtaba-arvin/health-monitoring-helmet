# Milestone acceptance checklist

A checked box means the evidence exists and is traceable to the stated verification method; a planned command, directory, skipped workflow, or unreviewed design does not satisfy a gate. Record evidence/commit references in docs/STATUS.md and docs/spec/COVERAGE-MATRIX.md.

## Documentation and specification completeness (current phase)

- [ ] Canonical `docs/spec/ENGINEERING.md` covers every source-document domain and is linked from README and agent instructions.
- [ ] Every canonical section maps to at least one detailed repository artifact and a row in COVERAGE-MATRIX.md.
- [ ] No ambiguity remains about authority order, normative language, unresolved engineering decisions and external prerequisites, confidentiality, or change control.
- [ ] All 12 components have purpose, boundary, repository path, dependencies, and hardware status documented.
- [ ] Requirements, hazards, sensor contracts, protocol, recording, alert FSM, privacy/security, test strategy, CI tiers, Git policy, scientific evidence, roadmap, and agent workflow are represented.
- [ ] Every unknown/proposed parameter is explicitly pending; no inferred hardware, sensor, threshold, protocol, regulatory or scientific decision is presented as selected or verified.
- [ ] README, AGENTS.md, STATUS.md, AGENT-READINESS.md, ENGINEERING-CONTRACT.md, ACCEPTANCE.md, evidence-based decisionS.md and COVERAGE-MATRIX.md agree on the canonical source and phase boundary.
- [x] Owner authorization for M0–M5 planning/implementation is recorded in Issue #4 and ADR 0014; milestone entry/exit gates and all evidence-based decisions remain mandatory.
- [ ] Documentation integrity validation checks canonical file presence, component placeholder documents, mandatory sections, and local links.
- [ ] The independent first-arrival test in ONBOARDING-TEST.md passes on a clean session without using chat history. A self-review or CI run is not an independent test.
- [x] Evidence-backed engineering and research decisions are agent-owned under ADR 0017; no separate owner yes/no, delegated attestation, or peer-review ceremony is required. External legal, ethics, consent, data-rights, procurement, and safety prerequisites remain mandatory where applicable.

## M0 — Foundation

- [x] Agent contract, status, ownership, engineering contract, ADR inventory, evidence-based decisions, and new-agent onboarding are present and internally consistent.
- [x] Multi-agent orchestration roles, dependency DAG, non-overlapping path ownership, and execution evidence contract are documented; task graph validator tests passed in PR #15 T1 run #44 on exact head `6cd8714ff8b19c5d124210d13c8694e8b422b4db`.
- [ ] Specification coverage matrix maps every major system obligation to source, implementation, tests, CI, hardware dependency, and applicable external prerequisites.
- [ ] Rust workspace and Python package smoke tests run reproducibly.
- [x] Python dependency lockfile policy is documented in ADR 0003: no Python dependencies exist yet; any future dependency requires a generated lockfile, pinned uv version, and locked CI validation.
- [ ] CI runs on Ubuntu 24.04 with least-privilege permissions and pinned third-party actions.
- [x] Required T1 checks are implemented, tested, and run on the exact PR head; docs-only changes have an explicit documentation validation path (verified by PR #20 T1 run #49 on exact head `781b651fd735e8ef18ae4b3e72dba29cda767576`).
- [x] The owner-authorized two-slot T1 admission policy (normal=2, lean=1, frozen=0 unless ci-allow) is implemented in PR #31 and exact-head CI passed on `b7f06e7e17798ea6b0e879b7ac3285e87b10a940` (`ci-pr` #301 and `ci-docs` #171).
- [x] Size guard rejects tracked files above 200 KiB and raw-data formats; isolated temporary-Git-repository tests prove 300 KiB rejection, exact-200-KiB acceptance, and CSV rejection without adding a large fixture to project history (T1 run #29, exact PR head SHA 6ba98e8efef4bf2d91a41b0ed934a4ba3d2882ba).
- [ ] Changes are delivered through a draft PR; no direct push to main.
- [x] Idempotent repository bootstrap script, labels, milestones, issue templates, and repository merge settings are implemented and unit-tested; PR #13 T1 run #41 passed on exact source head `4f76cf55ca206241e0a46c13dc6806fe0d67a6f9`.
- [x] Owner live readback confirmed labels, M0–M5 milestones, public visibility, squash-only/manual merge, auto-merge off, delete-branch-on-merge, wiki off, and projects off; see Issue #4.
- [x] The post-push main guard rejects unassociated commits, non-linear history, non-Conventional-Commit subjects, and PRs without an Issue reference; T1 unit tests and live post-merge runs #7, #8, and #9 passed. It detects after the push and does not replace branch protection.
- [x] CI budget enforcement, billing integration, and private backup/restore are explicitly excluded from M0 exit criteria. No peer code review or owner-attestation ceremony is used; material decisions are recorded under ADR 0017 with authoritative sources, trade-offs, tests, and exact-head CI. These boundaries are recorded in Issue #4 and the governance ADRs. `CI_MODE` is admission policy only, not a billing measurement.
- [ ] Independent Blind Onboarding must pass in a genuinely separate clean agent session; self-review is not accepted.
- [ ] All M0 acceptance rows have evidence; no blocked row is marked complete.

## M1 — Core and simulator

- [ ] Deterministic core interfaces, units, timestamp semantics, invalid-input semantics, and resource bounds are documented and verified by automated contract tests.
- [ ] Candidate sensor contracts are traceable to identified datasheets; simulator generators and HAL adapters conform to the same raw-data contracts. Final physical configuration requires an evidence-backed ADR and identified hardware; procurement/payment authorization remains a separate external prerequisite.
- [ ] HR/SpO2 and motion/fall algorithm choices require explicit evidence-based decision; implementations are evaluated against documented reference methods. No physiological accuracy claim is allowed without appropriate real-data validation.
- [ ] Safety transitions, fault cases, queue overflow, watchdog and stale-state behaviours have acceptance tests.
- [ ] Differential tests use an independent reference and fixed seeds.
- [ ] Simulation is labelled implementation verification, not accuracy validation.
- [ ] PyO3 binding calls the exact Rust core and parity tests demonstrate equivalence.

## M2 — Protocol and firmware

- [ ] Protocol schema and byte-level parameters are specified in an ADR with versioned golden vectors, fuzzing, and deterministic replay tests. Cryptographic/authentication/key-lifecycle choices require explicit evidence-based decision.
- [ ] Rust and Python codecs agree byte-for-byte on versioned, documented golden vectors.
- [ ] Fuzzing, malformed-frame, replay, loss, duplication, corruption and fault-injection results are reproducible.
- [ ] Cryptographic design uses audited libraries and an approved key lifecycle; no bespoke primitives.
- [ ] Firmware boots in a documented emulator; no hardware claim from emulator alone.
- [ ] Watchdog, DMA/timer scheduling, bounded queues and local alert independence are verified.

## M3 — Gateway and dashboard

- [ ] Local-first storage, crash recovery, replay, authentication, authorization, privacy, retention, fault/stale states and rate limits are tested.
- [ ] End-to-end replay produces deterministic alert events.
- [ ] Remote access uses hardened TLS/authentication configuration verified by automated security tests; security-sensitive identity/key-lifecycle choices require evidence-based decision. Logs exclude raw/identifying health data.
- [ ] Privacy, retention, access, and deletion decisions are recorded in an accepted evidence-backed ADR and verified by executable tests; applicable external legal/ethics/data-owner prerequisites remain required.

## M4 — Hardware-ready

M4 is the final engineering milestone. Complete the software-only work that does not require physical access before the physical acceptance run:
- [ ] Deterministic software IrDA SIR pulse engine and bounded adapter pass host/fault-injection tests (Issue #528); this does not select or verify a physical transceiver.
- [ ] Power-fail-safe journal and boot-recovery algorithm pass storage fault-injection tests (Issue #529); this does not prove a specific flash device's atomicity.

- [ ] Board, sensor and optical/link components are physically identified and approved.
- [ ] Simulator and real-driver conformance suites are defined and run.
- [ ] Bring-up/calibration procedures documented; synthetic recording round-trips.
- [ ] Physical tests include sensor presence/self-test, power/brownout, watchdog, EMI, link, alert path, mounting and battery duty-cycle.
- [ ] Physical test evidence identifies board/sensor revision, calibration, environment, procedure, result, and test operator/observer.

## M5 — Scientific evidence

M5 is the scientific research/validation phase and MUST NOT enter until M4-GATE #81 accepts the completed engineering and physical HIL evidence. ADRs and engineering design research used to implement M0–M4 are not M5 participant research.

- [ ] Hypotheses, endpoints, exclusions, statistical analysis and confirmatory claims are preregistered.
- [ ] Ethics approval, consent, data rights, dataset licences and publication permissions are recorded.
- [ ] Confirmatory evaluation uses approved real data and identified reference instruments.
- [ ] Every paper claim links to reproducible manifests, immutable outputs, software/data versions and analysis code.
- [ ] A reproducible independent rerun and explicit evidence-based decision in ChatGPT are required before claims are submitted; external publication-venue review is outside the repository's engineering workflow.
- [ ] Simulation and public-dataset results are not presented as real-world physiological validation.
