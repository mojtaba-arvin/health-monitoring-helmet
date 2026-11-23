# Specification coverage and evidence matrix

Status: living traceability index. It distinguishes specification coverage from implementation and verification. Update this file in the same PR that changes the corresponding reality.

## Status semantics

- **DOCUMENTED**: a normative or explanatory contract exists.
- **IMPLEMENTED**: corresponding code/configuration exists.
- **TESTED**: named executable test passed.
- **CI_VERIFIED**: required workflow passed on the exact PR head SHA.
- **HARDWARE_VERIFIED**: physical hardware evidence exists.
- **SCIENTIFICALLY_VALIDATED**: approved scientific evidence exists.
- **BLOCKED / UNVERIFIED / NOT_STARTED**: see `docs/spec/AGENT-READINESS.md`.

A row may have multiple states. Never infer a later state from an earlier one. This matrix is a navigation aid, not a substitute for reading the underlying contract and implementation.

## System and architecture

| Domain | Normative source | Implementation / evidence location | Current state | Gap / next proof |
|---|---|---|---|---|
| Purpose, intended use, non-medical limitation | ENGINEERING-CONTRACT §1 | README, ENGINEERING-CONTRACT | DOCUMENTED | Human review whenever intended use changes. |
| Monorepo components and responsibilities | ENGINEERING-CONTRACT §2 | README architecture map; component directories | DOCUMENTED; mostly NOT_STARTED | Each component needs an implementation issue and acceptance tests. |
| Data flow and dependency direction | ENGINEERING-CONTRACT §3, §6 | crates and adapters | DOCUMENTED; partial skeleton | Add architecture tests and dependency-boundary review. |
| Shared deterministic Rust core | ENGINEERING-CONTRACT §1, §3, §6 | crates/helmet-core | IMPLEMENTED only for timestamp/fault primitives | Algorithms and parity tests remain NOT_STARTED. |
| HAL ports and real/sim adapters | ENGINEERING-CONTRACT §2, §4, §7 | crates/helmet-hal | IMPLEMENTED minimal contract | Sensor-specific adapters BLOCKED on approved parts/datasheets. |
| Python binding uses same Rust core | ENGINEERING-CONTRACT §2, §3 | crates/helmet-py | NOT_STARTED | PyO3/maturin implementation and byte/behaviour parity tests. |
| Firmware/Embassy, timers, DMA, watchdog, local alert | ENGINEERING-CONTRACT §2, §8 | firmware/ | NOT_STARTED | Board and peripherals require human selection; HIL later. |
| Simulator and deterministic fault injection | ENGINEERING-CONTRACT §7, §9 | sim/ | NOT_STARTED | Synthetic models, seeded scenarios, and fault acceptance tests. |
| Gateway, local-first SQLite WAL, API and replay | ENGINEERING-CONTRACT §2, §4, §8 | gateway/ | NOT_STARTED | Service, recovery, authentication, replay and E2E tests. |
| Dashboard, stale/fault visibility and replay | ENGINEERING-CONTRACT §2, §8 | dashboard/ | NOT_STARTED | UI and accessibility/E2E acceptance. |
| HIL and driver conformance | ENGINEERING-CONTRACT §7 | hil/ | NOT_STARTED; HARDWARE BLOCKED | Physical board, sensors, probe, calibration and test evidence. |

## Sensor, signal-processing, alert, and protocol contracts

| Domain | Normative source | Implementation / evidence location | Current state | Gap / next proof |
|---|---|---|---|---|
| Sensor model, revision, units, range, noise, sample rate, calibration | ENGINEERING-CONTRACT §4; `contracts/sensors/` | contracts/sensors/, crates/helmet-hal | DOCUMENTED requirement only; no approved sensor contract | Select actual datasheets and approve each contract; do not assume defaults. |
| PPG HR estimation and motion-artifact rejection | ENGINEERING-CONTRACT §2, §7 | crates/helmet-core; eval/ | NOT_STARTED | Algorithm, quality gating, public-dataset verification, then approved real-data validation. |
| SpO2 estimation and invalid-estimate rejection | ENGINEERING-CONTRACT §2, §7 | crates/helmet-core; eval/ | NOT_STARTED | Independent reference instrument and approved real-data protocol. |
| IMU orientation, body state, impact/fall/stillness | ENGINEERING-CONTRACT §2, §8 | crates/helmet-core; sim/ | NOT_STARTED | Mounting contract, model-based tests, licensed data, later physical testing. |
| Alert FSM, debounce, hysteresis, latch, fault precedence | ENGINEERING-CONTRACT §4; hazards HAZ-05/09 | crates/helmet-core | DOCUMENTED; NOT_STARTED | Human-approved transition table and exhaustive state/event tests. |
| Thresholds, timing and numeric performance targets | ENGINEERING-CONTRACT §5 | requirements.yaml, ADRs | PROPOSED / NOT APPROVED | Human decision and rationale ADR; no inferred defaults. |
| Protocol schema and versioning | ENGINEERING-CONTRACT §4; proto/README.md | proto/protocol.cddl | DOCUMENTED DRAFT only | Normative byte-level ADR and independent review. |
| Framing, CRC, max length, unknown fields, error policy | ENGINEERING-CONTRACT §4 | crates/helmet-proto; proto/ | NOT_STARTED; BLOCKED on ADR | Define all parameters; Rust/Python golden vectors and fuzz tests. |
| MAC, replay protection, key management, confidentiality | ENGINEERING-CONTRACT §4, §8 | crates/helmet-proto; security docs | BLOCKED on human threat-model decision | Audited cryptographic design; never custom primitives. |
| IR FEC and packet-loss handling | ENGINEERING-CONTRACT §4, §7 | proto/, sim/ | OPTIONAL / NOT_STARTED | Version separately; prove with channel simulation and fault injection. |
| Recording schema, Parquet, manifest, replay | ENGINEERING-CONTRACT §4 | gateway/, eval/, evidence/ | DOCUMENTED; NOT_STARTED | Versioned schema and synthetic-only round-trip tests. |

## Requirements, hazards, testing, CI, and governance

| Domain | Normative source | Implementation / evidence location | Current state | Gap / next proof |
|---|---|---|---|---|
| Requirement IDs and hazard links | ENGINEERING-CONTRACT §5 | docs/requirements/requirements.yaml; docs/safety/hazards.yaml | DOCUMENTED; trace tool IMPLEMENTED | Expand coverage as requirements become implemented; validate every PR. |
| Requirement-to-test traceability | ENGINEERING-CONTRACT §5 | tools/trace.py | IMPLEMENTED; T1 previously passed | Ensure implemented status cannot outpace a passing named test. |
| FMEA/hazard detection, mitigation, verification | ENGINEERING-CONTRACT §8 | docs/safety/hazards.yaml | DOCUMENTED preliminary | Risk ratings/residual risk need human review; add hazards as design evolves. |
| Unit/property/FSM/golden/differential/fuzz/mutation tests | ENGINEERING-CONTRACT §9 | crates/*/tests, tests/, eval/ | Only foundation smoke/unit tests currently | Implement by component; record seed, command, SHA and results. |
| Renode simulation and fault injection | ENGINEERING-CONTRACT §7, §9 | sim/, firmware/, hil/ | NOT_STARTED | Emulator/model integration; explicitly implementation verification only. |
| Hardware-in-loop and calibration | ENGINEERING-CONTRACT §7 | hil/, evidence/ | BLOCKED | Requires physical hardware and approved procedures. |
| T0/T1/T2/T3/T4 CI tiers | ENGINEERING-CONTRACT §9, §10 | .github/workflows/ | T1 partial; remaining tiers NOT_STARTED | Do not add scheduled/heavy jobs until commands, quotas, permissions and cost controls are real. |
| Formatting, clippy, tests, traceability, size guard | ci-pr.yml; AGENTS.md | .github/workflows/ci-pr.yml; tools/ | T1 previously CI_VERIFIED on PR #3 SHA only | Re-run on this PR head; workflow currently excludes docs-only PRs. |
| Secrets, dependency/license, Python strict lint, SBOM | ENGINEERING-CONTRACT §8–10 | .github/workflows/, config | NOT_STARTED / UNVERIFIED | Add only executable, pinned checks with tests and documented tool versions. |
| Git branching, PR review, main guard | AGENTS.md; ENGINEERING-CONTRACT §10 | GitHub workflow/settings | DOCUMENTED; branch protections not verified | Verify enforcement; main-guard is detective, not preventive. |
| Size guard and negative test | AGENTS.md; Issue #4 | tools/size_guard.py | Guard IMPLEMENTED; negative test OPEN | Prove tracked 300 KiB blob rejected without retaining fixture in main history. |
| Reproducible dependencies and uv.lock | Issue #4 | pyproject.toml, uv.lock | BLOCKED / NOT VERIFIED | Generate and validate with chosen uv version. |
| Budget, billing, CI_MODE, Codespaces | ENGINEERING-CONTRACT §10; Issue #4 | tools/, workflows | UNVERIFIED | Verify account endpoint/permissions; otherwise record alternative ADR. |
| Evidence repository, backup and restore | ENGINEERING-CONTRACT §4, §10; Issue #4 | evidence/ and private archive | BLOCKED | Provision private repo, verify least privilege, backup, restore and release permissions. |
| Scientific preregistration, ethics, data rights, claims | ENGINEERING-CONTRACT §7; M5 acceptance | eval/, evidence/ | NOT_STARTED / BLOCKED | Approved protocol, ethics/data permission, reference instruments, independent rerun. |
| Confidentiality and agent prompt hygiene | ENGINEERING-CONTRACT §1, §8; AGENTS.md | repo-wide | DOCUMENTED | Review every artifact/CI log before publishing; private material stays out of Git. |

## Known foundation requirements

| ID | Description | Code/test pointer | Current evidence |
|---|---|---|---|
| SYS-01 | Strictly monotonic sample timestamps at core boundary | crates/helmet-core/src/lib.rs | Foundation test exists; verify exact SHA/run before claiming current CI. |
| SYS-02 | Sensor unavailability is explicit fault, never healthy value | crates/helmet-hal/src/lib.rs | Foundation test exists; verify exact SHA/run before claiming current CI. |

## Coverage rules

1. Every requirement must have one stable ID, one owner, one status, and a verification method.
2. Every implemented requirement must link to an executable test or explicitly approved human/hardware verification.
3. Every hazard must link to requirements, detection, mitigation, and verification.
4. Planned/proposed requirements remain visible; they are not “covered” merely because a document mentions them.
5. A row changes to TESTED only with a passing result and reproducible command. CI_VERIFIED requires exact head SHA.
6. A row changes to HARDWARE_VERIFIED or SCIENTIFICALLY_VALIDATED only with approved, retained evidence and human sign-off.
7. If a requirement is withdrawn or not applicable, preserve its ID and record rationale/approval; do not delete history.
