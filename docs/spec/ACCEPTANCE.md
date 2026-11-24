# Milestone acceptance checklist

A checked box means the evidence exists and has been reviewed; a planned command, directory, skipped workflow, or unreviewed design does not satisfy a gate. Record evidence/commit references in docs/STATUS.md and docs/spec/COVERAGE-MATRIX.md.

## Documentation and specification completeness (current phase)

- [ ] Canonical `docs/spec/ENGINEERING.md` covers every source-document domain and is linked from README and agent instructions.
- [ ] Every canonical section maps to at least one detailed repository artifact and a row in COVERAGE-MATRIX.md.
- [ ] No ambiguity remains about authority order, normative language, unresolved human decisions, confidentiality, or change control.
- [ ] All 12 components have purpose, boundary, repository path, dependencies, and hardware status documented.
- [ ] Requirements, hazards, sensor contracts, protocol, recording, alert FSM, privacy/security, test strategy, CI tiers, Git policy, scientific evidence, roadmap, and agent workflow are represented.
- [ ] Every unknown/proposed parameter is explicitly pending; no inferred hardware, sensor, threshold, protocol, regulatory or scientific decision is presented as approved.
- [ ] README, AGENTS.md, STATUS.md, AGENT-READINESS.md, ENGINEERING-CONTRACT.md, ACCEPTANCE.md, HUMAN-GATES.md and COVERAGE-MATRIX.md agree on the canonical source and phase boundary.
- [x] Owner authorization for M0–M5 planning/implementation is recorded in Issue #4 and ADR 0014; milestone entry/exit gates and all human gates remain mandatory.
- [ ] Documentation integrity validation checks canonical file presence, component placeholder documents, mandatory sections, and local links.
- [ ] The independent first-arrival test in ONBOARDING-TEST.md passes on a clean session without using chat history. A self-review or CI run is not an independent test.
- [ ] Human review approves the specification baseline before any phase transition to product development.

## M0 — Foundation

- [x] Agent contract, status, ownership, engineering contract, ADR inventory, human gates, and new-agent onboarding are present and internally consistent.
- [x] Multi-agent orchestration roles, dependency DAG, non-overlapping path ownership, and execution evidence contract are documented; task graph validator tests passed in PR #15 T1 run #44 on exact head `6cd8714ff8b19c5d124210d13c8694e8b422b4db`.
- [ ] Specification coverage matrix maps every major system obligation to source, implementation, tests, CI, hardware dependency, and human decision.
- [ ] Rust workspace and Python package smoke tests run reproducibly.
- [x] Python dependency lockfile policy is documented in ADR 0003: no Python dependencies exist yet; any future dependency requires a generated lockfile, pinned uv version, and locked CI validation.
- [ ] CI runs on Ubuntu 24.04 with least-privilege permissions and pinned third-party actions.
- [x] Required T1 checks are implemented, tested, and run on the exact PR head; docs-only changes have an explicit documentation validation path (verified by PR #20 T1 run #49 on exact head `781b651fd735e8ef18ae4b3e72dba29cda767576`).
- [x] The owner-authorized two-slot T1 admission policy (normal=2, lean=1, frozen=0 unless ci-allow) is implemented in PR #31 and exact-head CI passed on `b7f06e7e17798ea6b0e879b7ac3285e87b10a940` (`ci-pr` #301 and `ci-docs` #171).
- [x] Size guard rejects tracked files above 200 KiB and raw-data formats; isolated temporary-Git-repository tests prove 300 KiB rejection, exact-200-KiB acceptance, and CSV rejection without adding a large fixture to project history (T1 run #29, exact PR head SHA 6ba98e8efef4bf2d91a41b0ed934a4ba3d2882ba).
- [ ] Changes are delivered through a draft PR; no direct push to main.
- [x] Idempotent repository bootstrap script, labels, milestones, issue templates, and repository merge settings are implemented and unit-tested; PR #13 T1 run #41 passed on exact source head `4f76cf55ca206241e0a46c13dc6806fe0d67a6f9`.
- [ ] Owner runs `just bootstrap-apply` from an authenticated GitHub CLI session with repository Administration write access and verifies live label, milestone, and repository-setting read-back; this environment did not execute the live account mutation.
- [x] The post-push main guard rejects unassociated commits, non-linear history, non-Conventional-Commit subjects, and PRs without an Issue reference; T1 unit tests and live post-merge runs #7, #8, and #9 passed. It detects after the push and does not replace branch protection.
- [x] CI budget enforcement, billing integration, private backup/restore, pre-product independent safety review, and acceptance reconciliation are explicitly excluded from M0 exit criteria by the owner decisions recorded in Issue #4, ADR 0013, and ADR 0016. `CI_MODE` is admission policy only, not a billing measurement.\n- [ ] Independent Blind Onboarding must pass in a genuinely separate clean agent session; self-review is not accepted.
- [ ] All M0 acceptance rows have evidence; no blocked row is marked complete.

## M1 — Core and simulator

- [ ] Deterministic core interfaces, units, timestamp semantics, invalid-input semantics, and resource bounds reviewed.
- [ ] Actual sensor contracts are approved from identified datasheets; simulator generators and HAL adapters conform to the same contracts.
- [ ] HR/SpO2 and motion/fall algorithms have independent reference evaluation; no physiological accuracy claim without approved real-data validation.
- [ ] Safety transitions, fault cases, queue overflow, watchdog and stale-state behaviours have acceptance tests.
- [ ] Differential tests use an independent reference and fixed seeds.
- [ ] Simulation is labelled implementation verification, not accuracy validation.
- [ ] PyO3 binding calls the exact Rust core and parity tests demonstrate equivalence.

## M2 — Protocol and firmware

- [ ] Protocol schema and all byte-level parameters reviewed through an approved ADR and independent review.
- [ ] Rust and Python codecs agree byte-for-byte on reviewed golden vectors.
- [ ] Fuzzing, malformed-frame, replay, loss, duplication, corruption and fault-injection results are reproducible.
- [ ] Cryptographic design uses audited libraries and an approved key lifecycle; no bespoke primitives.
- [ ] Firmware boots in a documented emulator; no hardware claim from emulator alone.
- [ ] Watchdog, DMA/timer scheduling, bounded queues and local alert independence are verified.

## M3 — Gateway and dashboard

- [ ] Local-first storage, crash recovery, replay, authentication, authorization, privacy, retention, fault/stale states and rate limits are tested.
- [ ] End-to-end replay produces deterministic alert events.
- [ ] Remote access uses reviewed TLS/authentication configuration; logs exclude raw/identifying health data.
- [ ] Privacy, retention, access, and deletion decisions receive human review.

## M4 — Hardware-ready

- [ ] Board, sensor and optical/link components are physically identified and approved.
- [ ] Simulator and real-driver conformance suites are defined and run.
- [ ] Bring-up/calibration procedures documented; synthetic recording round-trips.
- [ ] Physical tests include sensor presence/self-test, power/brownout, watchdog, EMI, link, alert path, mounting and battery duty-cycle.
- [ ] Physical test evidence identifies board/sensor revision, calibration, environment, procedure, result and reviewer.

## M5 — Scientific evidence

- [ ] Hypotheses, endpoints, exclusions, statistical analysis and confirmatory claims are preregistered.
- [ ] Ethics approval, consent, data rights, dataset licences and publication permissions are recorded.
- [ ] Confirmatory evaluation uses approved real data and identified reference instruments.
- [ ] Every paper claim links to reproducible manifests, immutable outputs, software/data versions and analysis code.
- [ ] Independent rerun and human scientific review approve claims before submission.
- [ ] Simulation and public-dataset results are not presented as real-world physiological validation.
